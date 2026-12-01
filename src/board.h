#ifndef BOARD_H
#define BOARD_H

#include <stdint.h>

void board_uart_init(void);
int board_uart_read(void);
void board_uart_putc(char value);
void board_uart_write(const char *text);
void board_uart_write_u32(uint32_t value);
void board_uart_write_i32(int32_t value);
_Noreturn void board_halt(void);

#endif
