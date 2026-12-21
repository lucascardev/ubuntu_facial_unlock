#define _GNU_SOURCE
#include <security/pam_ext.h>
#include <security/pam_modules.h>
#include <systemd/sd-bus.h>
#include <systemd/sd-login.h>

#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define STATE_DIR "/run/facial-unlock"
#define PASSWORD_DATA "facial-unlock-password"
#define SCAN_DATA "facial-unlock-scan"

static int password_policy(const char *action, uid_t uid)
{
    char uid_text[32];
    char *const args[] = {"/usr/bin/timeout", "3s", "/usr/bin/python3", "-I",
        "/usr/lib/facial-unlock/policy.py", (char *) action, uid_text, NULL};
    char *const env[] = {NULL};
    pid_t child;
    pid_t result;
    int status;

    snprintf(uid_text, sizeof(uid_text), "%lu", (unsigned long) uid);
    if (posix_spawn(&child, args[0], NULL, NULL, args, env) != 0)
        return 0;
    do {
        result = waitpid(child, &status, 0);
    } while (result < 0 && errno == EINTR);
    return result == child && WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

static void remove_scan(pam_handle_t *pamh, void *data, int status)
{
    (void) pamh;
    (void) status;
    if (data) {
        unlink(data);
        free(data);
    }
}

static void show_scan(pam_handle_t *pamh, const char *user, const char *screen)
{
    char *path = NULL;
    if (asprintf(&path, STATE_DIR "/%s-%s-XXXXXX", screen, user) < 0)
        return;
    int fd = mkostemp(path, O_CLOEXEC);
    if (fd < 0) {
        free(path);
        return;
    }
    close(fd);
    if (pam_set_data(pamh, SCAN_DATA, path, remove_scan) != PAM_SUCCESS)
        remove_scan(pamh, path, PAM_ABORT);
}

static void animate_terminal(void)
{
    const char *frames[] = {
        "\rReconhecimento facial [=  ]",
        "\rReconhecimento facial [ = ]",
        "\rReconhecimento facial [  =]",
    };
    const struct timespec interval = {.tv_nsec = 110000000};
    int fd = open("/dev/tty", O_WRONLY | O_CLOEXEC | O_NOCTTY | O_NONBLOCK);
    if (fd < 0)
        return;
    if (tcgetpgrp(fd) == getpgrp()) {
        for (size_t i = 0; i < sizeof(frames) / sizeof(frames[0]); i++) {
            if (write(fd, frames[i], strlen(frames[i])) < 0)
                break;
            nanosleep(&interval, NULL);
        }
        const char clear[] = "\r                          \r";
        if (write(fd, clear, sizeof(clear) - 1) < 0) {
            close(fd);
            return;
        }
    }
    close(fd);
}

static int session_is_locked(const char *session)
{
    sd_bus *bus = NULL;
    sd_bus_message *reply = NULL;
    const char *path;
    int locked = 0;
    int result = sd_bus_open_system(&bus);

    if (result >= 0)
        result = sd_bus_set_method_call_timeout(bus, 1000000);
    if (result >= 0)
        result = sd_bus_call_method(bus, "org.freedesktop.login1",
            "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
            "GetSession", NULL, &reply, "s", session);
    if (result >= 0)
        result = sd_bus_message_read(reply, "o", &path);
    if (result > 0)
        result = sd_bus_get_property_trivial(bus, "org.freedesktop.login1",
            path, "org.freedesktop.login1.Session", "LockedHint", NULL, 'b',
            &locked);
    else if (result == 0)
        result = -1;

    sd_bus_message_unref(reply);
    sd_bus_unref(bus);
    return result >= 0 ? !!locked : -1;
}

static int eligible_session(const char *session, uid_t uid)
{
    uid_t owner;
    char *seat = NULL;
    char *type = NULL;
    int eligible = sd_session_get_uid(session, &owner) >= 0 && owner == uid
        && sd_session_is_active(session) > 0
        && sd_session_is_remote(session) == 0
        && sd_session_get_seat(session, &seat) >= 0
        && strcmp(seat, "seat0") == 0
        && sd_session_get_type(session, &type) >= 0
        && (strcmp(type, "wayland") == 0 || strcmp(type, "x11") == 0);
    free(type);
    free(seat);
    return eligible;
}

static int eligible_terminal(pam_handle_t *pamh, const char *user, uid_t uid)
{
    const void *caller;
    const void *tty_item;
    char *session = NULL;
    uid_t owner;

    if (pam_get_item(pamh, PAM_RUSER, &caller) != PAM_SUCCESS
        || !caller || strcmp(caller, user) != 0
        || pam_get_item(pamh, PAM_TTY, &tty_item) != PAM_SUCCESS || !tty_item)
        return 0;

    const char *tty = tty_item;
    if (strncmp(tty, "/dev/", 5) == 0)
        tty += 5;
    if (strncmp(tty, "pts/", 4) != 0 || !tty[4]
        || tty[4 + strspn(tty + 4, "0123456789")])
        return 0;

    int result = sd_pid_get_session(0, &session);
    // GNOME terminals can run in a systemd user unit outside the login scope.
    // An explicit login scope, including an SSH session, takes precedence.
    if (result == -ENODATA) {
        int fd = open("/dev/tty", O_RDONLY | O_NOCTTY | O_CLOEXEC);
        if (fd < 0)
            return 0;
        pid_t leader = tcgetsid(fd);
        close(fd);
        if (leader < 0)
            return 0;
        result = sd_pid_get_session(leader, &session);
        if (result == -ENODATA
            && sd_pid_get_owner_uid(leader, &owner) >= 0 && owner == uid
            && sd_pid_get_owner_uid(0, &owner) >= 0 && owner == uid)
            result = sd_seat_get_active("seat0", &session, NULL);
    }
    int eligible = result >= 0 && eligible_session(session, uid)
        && session_is_locked(session) == 0;
    free(session);
    return eligible;
}

static int eligible_system_prompt(uid_t uid)
{
    struct ucred peer;
    socklen_t peer_size = sizeof(peer);
    int pidfd;
    socklen_t fd_size = sizeof(pidfd);
    char executable[128];
    char path[64];
    char *session = NULL;
    uid_t owner;

    if (getsockopt(STDIN_FILENO, SOL_SOCKET, SO_PEERCRED, &peer, &peer_size) < 0
        || peer.uid != uid || peer.pid <= 0
        || getsockopt(STDIN_FILENO, SOL_SOCKET, SO_PEERPIDFD, &pidfd, &fd_size) < 0)
        return 0;
    snprintf(path, sizeof(path), "/proc/%ld/exe", (long) peer.pid);
    ssize_t length = readlink(path, executable, sizeof(executable) - 1);
    int result = -1;
    if (length > 0) {
        executable[length] = '\0';
        if (strcmp(executable, "/usr/bin/gnome-shell") == 0) {
            result = sd_pidfd_get_session(pidfd, &session);
            if (result == -ENODATA && sd_pidfd_get_owner_uid(pidfd, &owner) >= 0 && owner == uid)
                result = sd_seat_get_active("seat0", &session, NULL);
        }
    }
    close(pidfd);
    int eligible = result >= 0 && eligible_session(session, uid)
        && session_is_locked(session) == 0;
    free(session);
    return eligible;
}

static int confirm_system_scan(pam_handle_t *pamh)
{
    char *choice = NULL;
    int result = pam_prompt(pamh, PAM_PROMPT_ECHO_OFF, &choice,
                            "%s", "Digite ROSTO para usar a webcam ou SENHA para continuar");
    int accepted = result == PAM_SUCCESS && choice && strcmp(choice, "ROSTO") == 0;
    if (choice) {
        explicit_bzero(choice, strlen(choice));
        free(choice);
    }
    return accepted;
}

static int local_gdm(pam_handle_t *pamh, const char *service)
{
    const void *remote;
    return strcmp(service, "gdm-password") == 0
        && pam_get_item(pamh, PAM_RHOST, &remote) == PAM_SUCCESS
        && (!remote || !*(const char *) remote);
}

PAM_EXTERN int pam_sm_authenticate(pam_handle_t *pamh, int flags, int argc,
                                   const char **argv)
{
    const void *service;
    const void *user;
    char *end;
    unsigned long uid;

    (void) flags;
    if (geteuid() != 0 || argc < 2 || argc > 3
        || pam_get_item(pamh, PAM_SERVICE, &service) != PAM_SUCCESS
        || !service
        || pam_get_item(pamh, PAM_USER, &user) != PAM_SUCCESS
        || !user || strcmp(user, argv[0]) != 0)
        return PAM_IGNORE;

    uid = strtoul(argv[1], &end, 10);
    if (end == argv[1] || *end || uid < 1000 || uid >= (uid_t) -1)
        return PAM_IGNORE;

    struct passwd entry;
    struct passwd *account = NULL;
    char buffer[16384];
    if (getpwnam_r(argv[0], &entry, buffer, sizeof(buffer), &account) != 0
        || !account || account->pw_uid != (uid_t) uid)
        return PAM_IGNORE;

    if (strcmp(service, "polkit-1") == 0 &&
        (argc == 2 || (argc == 3 && strcmp(argv[2], "auto") == 0))) {
        if (!eligible_system_prompt((uid_t) uid))
            return PAM_IGNORE;
        if (argc == 2 && !confirm_system_scan(pamh))
            return PAM_IGNORE;
        show_scan(pamh, argv[0], "system");
        return PAM_SUCCESS;
    }

    if (argc == 3) {
        if (strcmp(argv[2], "stop") == 0)
            pam_set_data(pamh, SCAN_DATA, NULL, NULL);
        else if (strcmp(argv[2], "confirm") == 0 && local_gdm(pamh, service)) {
            pam_set_data(pamh, SCAN_DATA, NULL, NULL);
            return password_policy("allowed", (uid_t) uid) ? PAM_SUCCESS : PAM_IGNORE;
        } else if (strcmp(argv[2], "password") == 0 && local_gdm(pamh, service)) {
            const void *token = NULL;
            static char password_supplied;
            if (pam_get_item(pamh, PAM_AUTHTOK, &token) == PAM_SUCCESS
                && token && *(const char *) token)
                pam_set_data(pamh, PASSWORD_DATA, &password_supplied, NULL);
        } else if (strcmp(argv[2], "lock") == 0 && local_gdm(pamh, service)) {
            // GDM sets this process variable for a reauthentication channel.
            const char *session = getenv("GDM_AUTH_SESSION_ID");
            if (session && *session && eligible_session(session, (uid_t) uid)
                && session_is_locked(session) == 1 && password_policy("allowed", (uid_t) uid)) {
                show_scan(pamh, argv[0], "lock");
                return PAM_SUCCESS;
            }
        }
        return PAM_IGNORE;
    }

    if (strcmp(service, "sudo") == 0 || strcmp(service, "sudo-i") == 0) {
        if (eligible_terminal(pamh, argv[0], (uid_t) uid)) {
            animate_terminal();
            return PAM_SUCCESS;
        }
    }

    return PAM_IGNORE;
}

PAM_EXTERN int pam_sm_setcred(pam_handle_t *pamh, int flags, int argc,
                              const char **argv)
{
    const void *service;
    const void *supplied;
    if (geteuid() == 0 && argc == 3 && strcmp(argv[2], "password") == 0
        && (flags & (PAM_ESTABLISH_CRED | PAM_REINITIALIZE_CRED))
        && pam_get_item(pamh, PAM_SERVICE, &service) == PAM_SUCCESS
        && service && local_gdm(pamh, service)
        && pam_get_data(pamh, PASSWORD_DATA, &supplied) == PAM_SUCCESS && supplied) {
        // GDM establishes credentials only after PAM accepted authentication.
        password_policy("password", (uid_t) strtoul(argv[1], NULL, 10));
    }
    return PAM_IGNORE;
}
