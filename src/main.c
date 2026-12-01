#include "FreeRTOS.h"
#include "event_groups.h"
#include "queue.h"
#include "task.h"
#include "timers.h"

#include "analysis.h"
#include "board.h"
#include "matrix.h"

#include <stdbool.h>

enum { COMM, SENSOR, ANALYSIS, ALARM, MONITOR, TASK_COUNT };

typedef struct { Frame raw; Reading filtered; } FilteredFrame;
typedef struct { FilteredFrame frame; unsigned label; uint32_t requested; } Decision;
typedef struct { Decision decision; TickType_t tick; uint32_t active; unsigned level; } Result;
typedef struct { uint32_t tick, received, rejected, completed, active, stale, stack_words; } Health;

static QueueHandle_t incoming, filtered, decisions, results, health;
static EventGroupHandle_t alarm_events;
static TaskHandle_t tasks[TASK_COUNT];
static volatile uint32_t received, rejected, completed;
static volatile TickType_t last_valid_frame;

static _Noreturn void panic(const char *message)
{
    taskDISABLE_INTERRUPTS();
    board_uart_write("PANIC,");
    board_uart_write(message);
    board_uart_write("\n");
    board_halt();
}

static void uart_field(int32_t value)
{
    board_uart_putc(',');
    board_uart_write_i32(value);
}

static void uart_reading(Reading sample)
{
    uart_field(sample.temperature);
    uart_field(sample.humidity);
    uart_field(sample.light);
}

static void publish_result(const Result *result)
{
    const Decision *d = &result->decision;
    board_uart_write("R");
    uart_field((int32_t)d->frame.raw.sequence);
    board_uart_putc(',');
    board_uart_write_u32(result->tick);
    uart_reading(d->frame.raw.reading);
    uart_reading(d->frame.filtered);
    uart_field((int32_t)d->label);
    uart_field((int32_t)d->requested);
    uart_field((int32_t)result->active);
    uart_field((int32_t)result->level);
    board_uart_putc('\n');
}

static void publish_health(const Health *status)
{
    const uint32_t values[] = {status->tick, status->received, status->rejected,
                               status->completed, status->active, status->stale, status->stack_words};
    board_uart_write("M");
    for (unsigned i = 0; i < sizeof(values) / sizeof(values[0]); ++i) {
        board_uart_putc(',');
        board_uart_write_u32(values[i]);
    }
    board_uart_putc('\n');
}

static bool number(const char **cursor, char end, int32_t *result)
{
    const char *text = *cursor;
    const bool negative = *text == '-';
    if (negative) { ++text; }
    int32_t value = 0;
    unsigned digits = 0;
    while (*text >= '0' && *text <= '9') {
        if (++digits > 9) { return false; }
        value = value * 10 + *text++ - '0';
    }
    if (!digits || *text != end) { return false; }
    *result = negative ? -value : value;
    *cursor = end ? text + 1 : text;
    return true;
}

static bool parse_frame(const char *text, Frame *frame)
{
    if (text[0] != 'S' || text[1] != ',') { return false; }
    text += 2;
    int32_t sequence;
    Reading *r = &frame->reading;
    if (!number(&text, ',', &sequence) || !number(&text, ',', &r->temperature) ||
        !number(&text, ',', &r->humidity) || !number(&text, '\0', &r->light)) {
        return false;
    }
    frame->sequence = (uint32_t)sequence;
    return sequence > 0 && r->temperature >= -200 && r->temperature <= 800 &&
           r->humidity >= 0 && r->humidity <= 1000 && r->light >= 0 && r->light <= 5000;
}

static void accept_line(const char *text, bool overflow)
{
    Frame frame = {0};
    if (overflow || !parse_frame(text, &frame)) {
        ++rejected;
        board_uart_write("E,INVALID_FRAME\n");
        return;
    }
    if (xQueueSend(incoming, &frame, 0u) != pdPASS) {
        ++rejected;
        board_uart_write("E,QUEUE_FULL\n");
        return;
    }
    last_valid_frame = xTaskGetTickCount();
    ++received;
}

static void comm_task(void *context)
{
    (void)context;
    char line[64];
    size_t length = 0;
    bool overflow = false;
    board_uart_write("READY,ENV_MONITOR,FreeRTOS-" tskKERNEL_VERSION_NUMBER "\n");

    for (;;) {
        int character;
        while ((character = board_uart_read()) >= 0) {
            /* Acknowledging each consumed byte lets a QEMU stdio sender pace input. */
            board_uart_putc('\x06');
            if (character == '\n') {
                line[length] = '\0';
                accept_line(line, overflow);
                length = 0;
                overflow = false;
            } else if (character != '\r') {
                if (length == sizeof(line) - 1) { overflow = true; }
                else { line[length++] = (char)character; }
            }
        }
        Result result;
        while (xQueueReceive(results, &result, 0u) == pdPASS) { publish_result(&result); }
        Health status;
        if (xQueueReceive(health, &status, 0u) == pdPASS) { publish_health(&status); }
        vTaskDelay(pdMS_TO_TICKS(1u));
    }
}

static void sensor_task(void *context)
{
    (void)context;
    MedianFilter filter = {0};
    for (;;) {
        FilteredFrame packet;
        if (xQueueReceive(incoming, &packet.raw, portMAX_DELAY) == pdPASS) {
            packet.filtered = filter_reading(&filter, packet.raw.reading);
            if (xQueueSend(filtered, &packet, portMAX_DELAY) != pdPASS) { panic("sensor queue"); }
        }
    }
}

static void analysis_task(void *context)
{
    (void)context;
    for (;;) {
        Decision decision;
        if (xQueueReceive(filtered, &decision.frame, portMAX_DELAY) == pdPASS) {
            decision.label = classify_reading(decision.frame.filtered);
            decision.requested = threshold_mask(decision.frame.filtered);
            if (xQueueSend(decisions, &decision, portMAX_DELAY) != pdPASS) { panic("analysis queue"); }
        }
    }
}

static bool link_is_stale(TickType_t *now)
{
    taskENTER_CRITICAL();
    *now = xTaskGetTickCount();
    const bool stale = received == 0 || *now - last_valid_frame >= pdMS_TO_TICKS(3000u);
    taskEXIT_CRITICAL();
    return stale;
}

static void alarm_task(void *context)
{
    (void)context;
    AlarmState state = {0};
    for (;;) {
        Result result;
        if (xQueueReceive(decisions, &result.decision, pdMS_TO_TICKS(2u)) == pdPASS) {
            const uint32_t previous = state.active;
            result.active = confirm_alarm(&state, result.decision.requested);
            result.level = alarm_level(result.active);
            result.tick = xTaskGetTickCount();
            if (previous != result.active) {
                xEventGroupClearBits(alarm_events, previous & ~result.active);
                xEventGroupSetBits(alarm_events, result.active & ~previous);
            }
            if (xQueueSend(results, &result, portMAX_DELAY) != pdPASS) { panic("output queue"); }
            ++completed;
        }
        TickType_t now;
        matrix_scan(link_is_stale(&now) ? 3u : alarm_level(state.active));
    }
}

static void monitor_task(void *context)
{
    (void)context;
    for (;;) {
        (void)ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        TickType_t now;
        const bool stale = link_is_stale(&now);
        uint32_t minimum = UINT32_MAX;
        for (unsigned i = 0; i < TASK_COUNT; ++i) {
            const uint32_t words = uxTaskGetStackHighWaterMark(tasks[i]);
            if (words < minimum) { minimum = words; }
        }
        const Health status = {now, received, rejected, completed,
                               xEventGroupGetBits(alarm_events), stale, minimum};
        if (xQueueOverwrite(health, &status) != pdPASS) { panic("health queue"); }
    }
}

static void monitor_timer(TimerHandle_t timer)
{
    (void)timer;
    xTaskNotifyGive(tasks[MONITOR]);
}

_Noreturn void firmware_assert_failed(const char *file, unsigned long line)
{
    taskDISABLE_INTERRUPTS();
    board_uart_write("PANIC,ASSERT,");
    board_uart_write(file);
    uart_field((int32_t)line);
    board_uart_putc('\n');
    board_halt();
}

void vApplicationMallocFailedHook(void) { panic("heap exhausted"); }
void vApplicationStackOverflowHook(TaskHandle_t task, char *name) { (void)task; panic(name); }

int main(void)
{
    board_uart_init();
    matrix_init();
    incoming = xQueueCreate(8u, sizeof(Frame));
    filtered = xQueueCreate(8u, sizeof(FilteredFrame));
    decisions = xQueueCreate(8u, sizeof(Decision));
    results = xQueueCreate(8u, sizeof(Result));
    health = xQueueCreate(1u, sizeof(Health));
    alarm_events = xEventGroupCreate();
    if (!incoming || !filtered || !decisions || !results || !health || !alarm_events) { panic("RTOS objects"); }

    if (xTaskCreate(comm_task, "CommTask", 256u, NULL, 4u, &tasks[COMM]) != pdPASS ||
        xTaskCreate(sensor_task, "SensorTask", 192u, NULL, 3u, &tasks[SENSOR]) != pdPASS ||
        xTaskCreate(analysis_task, "AnalysisTask", 256u, NULL, 2u, &tasks[ANALYSIS]) != pdPASS ||
        xTaskCreate(alarm_task, "AlarmTask", 256u, NULL, 3u, &tasks[ALARM]) != pdPASS ||
        xTaskCreate(monitor_task, "MonitorTask", 256u, NULL, 1u, &tasks[MONITOR]) != pdPASS) { panic("RTOS tasks"); }

    TimerHandle_t timer = xTimerCreate("health", pdMS_TO_TICKS(1000u), pdTRUE, NULL, monitor_timer);
    if (!timer || xTimerStart(timer, 0u) != pdPASS) { panic("health timer"); }
    vTaskStartScheduler();
    panic("scheduler returned");
}
