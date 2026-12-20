/* Included only by the Linux bench scenario. No unwinding, symbolising or
 * reading arbitrary stack bytes from a fatal-signal handler. */
#include <signal.h>
#include <stdint.h>
#include <ucontext.h>

static _Alignas(16) unsigned char scenario_crash_stack[128 * 1024];

static char* scenario_crash_text(char* out, const char* text)
{
    while (*text)
        *out++ = *text++;
    return out;
}

static char* scenario_crash_hex(char* out, uintptr_t value)
{
    static const char digits[] = "0123456789abcdef";
    *out++ = '0';
    *out++ = 'x';
    for (unsigned n = 2 * sizeof(value); n != 0; --n)
        *out++ = digits[(value >> (4 * (n - 1))) & 15];
    return out;
}

static void scenario_crash_report(int signum, siginfo_t* info, void* context)
{
    uintptr_t ip = 0, sp = 0, fp = 0;
#if defined(__x86_64__) && defined(REG_RIP)
    const ucontext_t* uc = context;
    ip = (uintptr_t)uc->uc_mcontext.gregs[REG_RIP];
    sp = (uintptr_t)uc->uc_mcontext.gregs[REG_RSP];
    fp = (uintptr_t)uc->uc_mcontext.gregs[REG_RBP];
#elif defined(__aarch64__)
    const ucontext_t* uc = context;
    ip = uc->uc_mcontext.pc;
    sp = uc->uc_mcontext.sp;
    fp = uc->uc_mcontext.regs[29];
#else
    (void)context;
#endif
    char line[160], *end = line;
    end = scenario_crash_text(end, "ARC_CRASH signal=");
    end = scenario_crash_hex(end, (uintptr_t)signum);
    end = scenario_crash_text(end, " fault=");
    end = scenario_crash_hex(end, info->si_code > 0 ? (uintptr_t)info->si_addr : 0);
    end = scenario_crash_text(end, " ip=");
    end = scenario_crash_hex(end, ip);
    end = scenario_crash_text(end, " sp=");
    end = scenario_crash_hex(end, sp);
    end = scenario_crash_text(end, " fp=");
    end = scenario_crash_hex(end, fp);
    *end++ = '\n';
    const ssize_t written = write(STDERR_FILENO, line, (size_t)(end - line));
    // Best effort: a short write or error does not delay the fatal signal.
    (void)written;
    /* SA_RESETHAND has restored the default for this signal. The current
     * signal is deferred until returning; raise preserves its signal exit. */
    if (raise(signum) != 0) _exit(128 + signum);
}

static bool scenario_crash_install(void)
{
    static const int fatal[] = { SIGSEGV, SIGBUS, SIGILL, SIGFPE };
    const stack_t stack = { .ss_sp = scenario_crash_stack, .ss_size = sizeof(scenario_crash_stack) };
    stack_t previous_stack;
    struct sigaction action = { 0 }, previous[sizeof(fatal) / sizeof(*fatal)];
    if (sigaltstack(&stack, &previous_stack) != 0) return false;
    action.sa_sigaction = scenario_crash_report;
    action.sa_flags = SA_SIGINFO | SA_ONSTACK | SA_RESETHAND;
    (void)sigemptyset(&action.sa_mask);
    for (size_t i = 0; i < sizeof(fatal) / sizeof(*fatal); ++i)
        (void)sigaddset(&action.sa_mask, fatal[i]);
    for (size_t i = 0; i < sizeof(fatal) / sizeof(*fatal); ++i) {
        if (sigaction(fatal[i], &action, &previous[i]) != 0) {
            while (i) {
                --i;
                (void)sigaction(fatal[i], &previous[i], NULL);
            }
            (void)sigaltstack(&previous_stack, NULL);
            return false;
        }
    }
    return true;
}
