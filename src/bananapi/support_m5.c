// SPDX-License-Identifier: MPL-2.0

#include <stdarg.h>
#include <stdint.h>

#include "platform/bananapi_m5.h"
#include "support.h"

#define UART_WFIFO   0x00
#define UART_CONTROL 0x08
#define UART_STATUS  0x0c
#define UART_TX_EN   (1U << 12)
#define UART_TX_FULL (1U << 21)

static bool serial_up;
static uintptr_t uart_base=BPI_M5_UART_BASE;

uintptr_t bpiM5UartAddress(void) { return uart_base; }
void bpiM5UseMappedUART(void) { uart_base=bpiM5PeripheralAddress(BPI_M5_UART_BASE); }

static void putByte(void* io_base, char chr)
{
    const uintptr_t base = (uintptr_t)io_base;
    if (!serial_up) {
        return;
    }
    if (chr == '\n') {
        putByte(io_base, '\r');
    }
    while (rd32le(base + UART_STATUS) & UART_TX_FULL) {
        __asm__ volatile("yield");
    }
    wr32le(base + UART_WFIFO, (uint8_t)chr);
    __asm__ volatile("dsb sy" ::: "memory");
}

void kprintf(const char* restrict format, ...)
{
    va_list args;
    va_start(args, format);
    vkprintf_pc(putByte, (void*)uart_base, format, args);
    va_end(args);
}

void vkprintf(const char* restrict format, va_list args)
{
    vkprintf_pc(putByte, (void*)uart_base, format, args);
}

void setup_serial(void)
{
    // U-Boot owns pinmux, clocks and the 115200 8N1 baud configuration.
    wr32le(uart_base + UART_CONTROL,
           rd32le(uart_base + UART_CONTROL) | UART_TX_EN);
    serial_up = true;
}

bool is_serial_up(void)
{
    return serial_up;
}

