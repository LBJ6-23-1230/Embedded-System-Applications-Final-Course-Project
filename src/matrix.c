#include "matrix.h"

#include <stdbool.h>
#include <stdint.h>

#define REG32(address) (*(volatile uint32_t *)(address))
#define GPIO_A 0x48000000u
#define GPIO_B 0x48000400u
#define GPIO_C 0x48000800u

typedef struct { uint32_t port; unsigned index; } Pin;

static const Pin rows[] = {
    {GPIO_B, 2}, {GPIO_A, 15}, {GPIO_A, 2}, {GPIO_A, 7},
    {GPIO_A, 6}, {GPIO_A, 5}, {GPIO_B, 0}, {GPIO_A, 3},
};
static const Pin data = {GPIO_A, 4}, clock = {GPIO_B, 1};
static const Pin reset = {GPIO_C, 3}, latch = {GPIO_C, 4}, bank = {GPIO_C, 5};
static const Pin alarm_led = {GPIO_B, 14};

/* Each byte is one row, with the leftmost pixel in bit 7. */
static const uint8_t patterns[4][8] = {
    {0x00, 0x00, 0x02, 0x06, 0x4c, 0x78, 0x30, 0x00},
    {0x00, 0x18, 0x18, 0x18, 0x18, 0x00, 0x18, 0x00},
    {0x00, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x00},
    {0x00, 0x00, 0x00, 0x7e, 0x7e, 0x00, 0x00, 0x00},
};
static const uint8_t colors[4][3] = {
    {25, 235, 100}, {255, 156, 10}, {255, 37, 38}, {62, 145, 255},
};

static void write_pin(Pin pin, bool high)
{
    REG32(pin.port + 0x18u) = 1u << (pin.index + (high ? 0u : 16u));
}

static void setup_pin(Pin pin)
{
    volatile uint32_t *mode = (volatile uint32_t *)(uintptr_t)pin.port;
    const unsigned shift = pin.index * 2u;
    write_pin(pin, false);
    *mode = (*mode & ~(3u << shift)) | (1u << shift);
}

static void shift_bit(bool high)
{
    write_pin(data, high);
    write_pin(clock, true);
    write_pin(clock, false);
}

static void shift_byte(uint8_t value)
{
    for (unsigned mask = 128; mask != 0; mask >>= 1) {
        shift_bit((value & mask) != 0);
    }
}

void matrix_init(void)
{
    REG32(0x4002104cu) |= 7u;
    for (unsigned row = 0; row < 8; ++row) { setup_pin(rows[row]); }
    setup_pin(data);
    setup_pin(clock);
    setup_pin(reset);
    setup_pin(latch);
    setup_pin(bank);
    setup_pin(alarm_led);

    /* Load the 6-bit current bank once, then use the 8-bit PWM bank for rows. */
    for (unsigned bit = 0; bit < 24u * 6u; ++bit) { shift_bit(true); }
    write_pin(bank, true);
    write_pin(reset, true);
    write_pin(latch, true);
}

void matrix_scan(unsigned status)
{
    static unsigned row;
    static unsigned frame_status = 3;
    if (row == 0) { frame_status = status; }
    const uint8_t pixels = patterns[frame_status][row];
    for (unsigned column = 0; column < 8; ++column) {
        const bool lit = (pixels & (1u << column)) != 0;
        for (unsigned channel = 0; channel < 3; ++channel) {
            shift_byte(lit ? colors[frame_status][2u - channel] : 0);
        }
    }

    write_pin(rows[(row + 7u) % 8u], false);
    write_pin(rows[row], true);
    write_pin(latch, false);
    write_pin(latch, true);
    write_pin(alarm_led, frame_status == 1 || frame_status == 2);
    row = (row + 1u) % 8u;
}
