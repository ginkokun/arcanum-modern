/* Parse a complete in-memory snapshot, never a line stream or a command shell. */
enum { SC_MAX_BYTES = 2048,
    SC_MAX_STEPS = 16,
    SC_MAX_STILL = 30,
    SC_MAX_OFFSET = 200 };
enum ScenarioOp { SC_LOAD,
    SC_STILL,
    SC_ALIGN,
    SC_PAN,
    SC_END,
    SC_WALK,
    SC_SAVE,
    SC_PROBE,
    SC_SURVEY };
typedef struct {
    enum ScenarioOp op;
    int32_t x, y;
} ScenarioStep;
typedef struct {
    ScenarioStep steps[SC_MAX_STEPS];
    unsigned count;
} ScenarioPlan;

static bool scenario_number(const char** cursor, int32_t* value)
{
    const char* p = *cursor;
    bool negative = *p == '-';
    if (negative) ++p;
    const char* start = p;
    int64_t number = 0;
    while (*p >= '0' && *p <= '9') {
        number = number * 10 + (*p++ - '0');
        if (number > (negative ? -(int64_t)INT32_MIN : INT32_MAX)) return false;
    }
    if (p == start || (p - start > 1 && *start == '0') || (negative && number == 0)) return false;
    *cursor = p;
    *value = (int32_t)(negative ? -number : number);
    return true;
}

static bool scenario_parse(const unsigned char* data, size_t size, ScenarioPlan* plan)
{
    if (!size || size > SC_MAX_BYTES || data[size - 1] != '\n') return false;
    ScenarioPlan parsed = { 0 };
    bool still = false, ended = false;
    unsigned still_seconds = 0;
    while (size) {
        char line[32];
        size_t length = 0;
        while (length < size && data[length] != '\n') {
            if (length == sizeof(line) - 1 || data[length] < 32 || data[length] > 126) return false;
            line[length] = (char)data[length];
            ++length;
        }
        if (!length || length == size || ended || parsed.count == SC_MAX_STEPS) return false;
        line[length] = '\0';
        data += length + 1;
        size -= length + 1;
        ScenarioStep* step = &parsed.steps[parsed.count++];
        if (parsed.count == 1) {
            if (strcmp(line, "load") != 0) return false;
            step->op = SC_LOAD;
        } else if (strncmp(line, "still ", 6) == 0) {
            const char* p = line + 6;
            if (!scenario_number(&p, &step->x) || *p || step->x < 1 || step->x > SC_MAX_STILL) return false;
            still_seconds += (unsigned)step->x;
            if (still_seconds > 60) return false;
            step->op = SC_STILL;
            still = true;
        } else if (strncmp(line, "align ", 6) == 0) {
            const char* p = line + 6;
            // Optional for existing scripts. If present, there is exactly one
            // alignment, directly after the observation still.
            if (parsed.count != 3 || parsed.steps[1].op != SC_STILL
                || !scenario_number(&p, &step->x) || *p++ != ' ' || !scenario_number(&p, &step->y) || *p) return false;
            step->op = SC_ALIGN;
        } else if (strncmp(line, "pan ", 4) == 0) {
            const char* p = line + 4;
            if (!scenario_number(&p, &step->x) || *p++ != ' ' || !scenario_number(&p, &step->y) || *p
                || step->x < -SC_MAX_OFFSET || step->x > SC_MAX_OFFSET
                || step->y < -SC_MAX_OFFSET || step->y > SC_MAX_OFFSET) return false;
            step->op = SC_PAN;
        } else if (strcmp(line, "end") == 0 && still) {
            step->op = SC_END;
            ended = true;
        } else {
            return false;
        }
    }
    if (!ended) return false;
    *plan = parsed;
    return true;
}
