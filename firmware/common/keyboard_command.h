#ifndef KEYBOARD_COMMAND_H
#define KEYBOARD_COMMAND_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t modifier;
    uint8_t reserved;
    uint8_t keycode[6];
} keyboard_report_t;

typedef struct { uint8_t held[32]; } keyboard_state_t;
typedef enum { CMD_DOWN, CMD_UP, CMD_ALLUP, CMD_PING, CMD_LEDS } command_kind_t;
typedef struct { command_kind_t kind; uint8_t keycode; } keyboard_command_t;
typedef struct { char text[48]; size_t used; bool discard; } command_line_t;
typedef enum { LINE_NONE, LINE_READY, LINE_INVALID } line_result_t;

line_result_t command_line_feed(command_line_t *line, unsigned char ch);
bool keyboard_parse_command(const char *line, keyboard_command_t *command);
// Returns false without changing state if DOWN would exceed six ordinary keys.
bool keyboard_apply_command(keyboard_state_t *state, keyboard_command_t command, bool button_a);
bool keyboard_build_report(const keyboard_state_t *state, bool button_a, keyboard_report_t *report);
bool keyboard_timed_out(const keyboard_state_t *state, uint32_t now, uint32_t last_command, uint32_t timeout);

#endif
