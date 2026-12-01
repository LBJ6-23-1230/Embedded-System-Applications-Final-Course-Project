#include "board.h"

#define MMIO32(address) (*(volatile uint32_t *)(address))
#define RCC_AHB2ENR MMIO32(0x4002104cu)
#define RCC_APB2ENR MMIO32(0x40021060u)
#define GPIOB_MODER MMIO32(0x48000400u)
#define GPIOB_AFRL MMIO32(0x48000420u)
#define USART1_CR1 MMIO32(0x40013800u)
#define USART1_BRR MMIO32(0x4001380cu)
#define USART1_ISR MMIO32(0x4001381cu)
#define USART1_RDR MMIO32(0x40013824u)
#define USART1_TDR MMIO32(0x40013828u)

void board_uart_putc(char value)
{
    while (!(USART1_ISR & (1u << 7))) { }
    USART1_TDR = (unsigned char)value;
}

int board_uart_read(void)
{
    return USART1_ISR & (1u << 5) ? (int)(USART1_RDR & 255u) : -1;
}

void board_uart_init(void)
{
    RCC_AHB2ENR |= 1u << 1;
    RCC_APB2ENR |= 1u << 14;
    /* USART1 uses PB6/PB7, alternate function 7. */
    GPIOB_MODER = (GPIOB_MODER & ~(15u << 12)) | (10u << 12);
    GPIOB_AFRL = (GPIOB_AFRL & ~(255u << 24)) | (0x77u << 24);
    USART1_BRR = 35u; /* 4 MHz reset clock, 115200 baud. */
    USART1_CR1 = (1u << 3) | (1u << 2) | 1u;
}

void board_uart_write(const char *text)
{
    while (*text != '\0') {
        board_uart_putc(*text++);
    }
}

void board_uart_write_u32(uint32_t value)
{
    char digits[10];
    unsigned length = 0;
    do {
        digits[length++] = (char)('0' + value % 10u);
        value /= 10u;
    } while (value != 0u);

    while (length != 0u) {
        board_uart_putc(digits[--length]);
    }
}

void board_uart_write_i32(int32_t value)
{
    if (value < 0) {
        board_uart_putc('-');
        board_uart_write_u32(0u - (uint32_t)value);
    } else {
        board_uart_write_u32((uint32_t)value);
    }
}

_Noreturn void board_halt(void)
{
    __asm__ volatile ("cpsid i" ::: "memory");
    for (;;) {
        __asm__ volatile ("wfi");
    }
}
