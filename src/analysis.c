#include "analysis.h"
#include "model_data.h"

#include <limits.h>

static int32_t median(int32_t first, int32_t second, int32_t third)
{
    if (first > second) { int32_t swap = first; first = second; second = swap; }
    if (second > third) { int32_t swap = second; second = third; third = swap; }
    return first > second ? first : second;
}

Reading filter_reading(MedianFilter *filter, Reading raw)
{
    filter->history[filter->next] = raw;
    filter->next = (filter->next + 1u) % 3u;
    if (filter->count < 3u) { ++filter->count; }
    if (filter->count < 3u) { return raw; }

    const Reading *p = filter->history;
    return (Reading) {
        median(p[0].temperature, p[1].temperature, p[2].temperature),
        median(p[0].humidity, p[1].humidity, p[2].humidity),
        median(p[0].light, p[1].light, p[2].light),
    };
}

static int32_t normalize(int32_t value, unsigned axis)
{
    const int32_t low = model_min[axis];
    const int32_t high = model_max[axis];
    if (value <= low) { return 0; }
    if (value >= high) { return 1024; }
    return (value - low) * 1024 / (high - low);
}

unsigned classify_reading(Reading sample)
{
    const int32_t point[] = {normalize(sample.temperature, 0), normalize(sample.humidity, 1), normalize(sample.light, 2)};
    uint32_t best[MODEL_K];
    uint8_t nearest[MODEL_K] = {0};
    unsigned votes[MODEL_CLASSES] = {0};
    for (unsigned rank = 0; rank < MODEL_K; ++rank) { best[rank] = UINT32_MAX; }

    for (unsigned i = 0; i < MODEL_COUNT; ++i) {
        uint32_t distance = 0;
        for (unsigned axis = 0; axis < 3; ++axis) {
            const int32_t difference = point[axis] - model_data[i][axis];
            distance += (uint32_t)(difference * difference);
        }
        for (unsigned rank = 0; rank < MODEL_K; ++rank) {
            if (distance >= best[rank]) { continue; }
            for (unsigned j = MODEL_K - 1; j > rank; --j) {
                best[j] = best[j - 1];
                nearest[j] = nearest[j - 1];
            }
            best[rank] = distance;
            nearest[rank] = (uint8_t)model_data[i][3];
            break;
        }
    }

    for (unsigned rank = 0; rank < MODEL_K; ++rank) { ++votes[nearest[rank]]; }
    unsigned winner = nearest[0];
    for (unsigned rank = 1; rank < MODEL_K; ++rank) {
        if (votes[nearest[rank]] > votes[winner]) { winner = nearest[rank]; }
    }
    return winner;
}

uint32_t threshold_mask(Reading sample)
{
    uint32_t flags = 0;
    if (sample.temperature >= 320) { flags |= HOT; }
    if (sample.humidity <= 300) { flags |= DRY; }
    if (sample.humidity >= 850) { flags |= WET; }
    if (sample.light <= 100) { flags |= LOW_LIGHT; }
    return flags;
}

uint32_t confirm_alarm(AlarmState *state, uint32_t mask)
{
    if (mask != state->candidate) {
        state->candidate = mask;
        state->consecutive = 1;
    } else if (state->consecutive < 3) {
        ++state->consecutive;
    }
    if (state->consecutive == 3) { state->active = state->candidate; }
    return state->active;
}

unsigned alarm_level(uint32_t active)
{
    if (active == 0) { return 0; }
    return (active & (active - 1u)) ? 2u : 1u;
}
