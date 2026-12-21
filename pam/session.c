#define _GNU_SOURCE
#include <security/pam_modules.h>
#include <systemd/sd-bus.h>
#include <systemd/sd-login.h>

#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <unistd.h>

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

PAM_EXTERN int pam_sm_authenticate(pam_handle_t *pamh, int flags, int argc,
                                   const char **argv)
{
    const void *service;
    const void *remote;
    const void *user;
    char *end;
    unsigned long uid;

    (void) flags;
    if (geteuid() != 0 || argc != 2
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

    if (strcmp(service, "sudo") == 0 || strcmp(service, "sudo-i") == 0)
        return eligible_terminal(pamh, argv[0], (uid_t) uid) ? PAM_SUCCESS : PAM_IGNORE;

    if (strcmp(service, "gdm-password") == 0
        && pam_get_item(pamh, PAM_RHOST, &remote) == PAM_SUCCESS
        && (!remote || !*(const char *) remote)) {
        // GDM sets this process variable for a reauthentication channel.
        const char *session = getenv("GDM_AUTH_SESSION_ID");
        if (session && *session && eligible_session(session, (uid_t) uid)
            && session_is_locked(session) == 1)
            return PAM_SUCCESS;
    }

    return PAM_IGNORE;
}

PAM_EXTERN int pam_sm_setcred(pam_handle_t *pamh, int flags, int argc,
                              const char **argv)
{
    (void) pamh;
    (void) flags;
    (void) argc;
    (void) argv;
    return PAM_IGNORE;
}
