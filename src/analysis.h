#ifndef ENVIRONMENT_ANALYSIS_H
#define ENVIRONMENT_ANALYSIS_H

#include <stdint.h>

enum { HOT = 1u, DRY = 2u, LOW_LIGHT = 4u, WET = 8u, STALE = 16u };

typedef struct {
    int32_t temperature;
    int32_t humidity;
    int32_t light;
} Reading;

typedef struct {
    uint32_t sequence;
    Reading reading;
} Frame;

typedef struct {
    Reading history[3];
    unsigned count;
    unsigned next;
} MedianFilter;

typedef struct {
    uint32_t active;
    uint32_t candidate;
    unsigned consecutive;
} AlarmState;

Reading filter_reading(MedianFilter *filter, Reading raw);
unsigned classify_reading(Reading sample);
uint32_t threshold_mask(Reading sample);
uint32_t confirm_alarm(AlarmState *state, uint32_t mask);
unsigned alarm_level(uint32_t active);

#endif
