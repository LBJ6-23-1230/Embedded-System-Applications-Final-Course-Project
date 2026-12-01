#include "board.h"

extern uint32_t _stack_top;
extern const uint32_t _data_load;
extern uint32_t _data_start, _data_end, _bss_start, _bss_end;

_Noreturn void Reset_Handler(void);
void SVC_Handler(void);
void PendSV_Handler(void);
void SysTick_Handler(void);
int main(void);

static _Noreturn void default_handler(void)
{
    board_uart_write("PANIC unexpected exception\r\n");
    board_halt();
}

__attribute__((section(".isr_vector"), aligned(512), used))
static const uintptr_t vectors[] = {
    [0] = (uintptr_t)&_stack_top,
    [1] = (uintptr_t)Reset_Handler,
    [2 ... 6] = (uintptr_t)default_handler,
    [11] = (uintptr_t)SVC_Handler,
    [12] = (uintptr_t)default_handler,
    [14] = (uintptr_t)PendSV_Handler,
    [15] = (uintptr_t)SysTick_Handler,
    [16 ... 97] = (uintptr_t)default_handler,
};

_Noreturn void Reset_Handler(void)
{
    const uint32_t *load = &_data_load;
    for (uint32_t *word = &_data_start; word < &_data_end; ++word) {
        *word = *load++;
    }
    for (uint32_t *word = &_bss_start; word < &_bss_end; ++word) {
        *word = 0u;
    }

    *(volatile uint32_t *)0xe000ed08u = (uint32_t)(uintptr_t)vectors;
    __asm__ volatile ("dsb\n\tisb" ::: "memory");
    (void)main();
    board_halt();
}
