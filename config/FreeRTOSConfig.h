#ifndef FREERTOS_CONFIG_H
#define FREERTOS_CONFIG_H

#define configCPU_CLOCK_HZ                     4000000UL
#define configTICK_RATE_HZ                     1000U
#define configTICK_TYPE_WIDTH_IN_BITS          TICK_TYPE_WIDTH_32_BITS
#define configMAX_PRIORITIES                   6U
#define configMINIMAL_STACK_SIZE               128U
#define configMAX_TASK_NAME_LEN                16U
#define configUSE_PREEMPTION                   1
#define configUSE_TIME_SLICING                 1
#define configUSE_IDLE_HOOK                    0
#define configUSE_TICK_HOOK                    0

#define configSUPPORT_DYNAMIC_ALLOCATION       1
#define configTOTAL_HEAP_SIZE                  (24U * 1024U)
#define configUSE_MALLOC_FAILED_HOOK            1
#define configCHECK_FOR_STACK_OVERFLOW         2
#define INCLUDE_xTaskDelayUntil                1
#define INCLUDE_vTaskSuspend                   1
#define INCLUDE_vTaskDelay                     1
#define INCLUDE_uxTaskGetStackHighWaterMark    1
#define configUSE_TIMERS                       1
#define configTIMER_TASK_PRIORITY              5U
#define configTIMER_QUEUE_LENGTH               4U
#define configTIMER_TASK_STACK_DEPTH           192U

#define configPRIO_BITS                        4U
#define configKERNEL_INTERRUPT_PRIORITY        (15U << (8U - configPRIO_BITS))
#define configMAX_SYSCALL_INTERRUPT_PRIORITY   (5U << (8U - configPRIO_BITS))
#define configCHECK_HANDLER_INSTALLATION       1

#define vPortSVCHandler                        SVC_Handler
#define xPortPendSVHandler                     PendSV_Handler
#define xPortSysTickHandler                    SysTick_Handler

_Noreturn void firmware_assert_failed(const char *file, unsigned long line);
#define configASSERT(condition)                       \
    do {                                              \
        if (!(condition)) {                           \
            firmware_assert_failed(__FILE__, __LINE__); \
        }                                             \
    } while (0)

#endif
