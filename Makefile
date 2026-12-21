CC ?= cc
CFLAGS ?= -O2
DESTDIR ?=
INSTALL ?= install

.PHONY: all install check

all: build/pam_facial_unlock.so

build/pam_facial_unlock.so: pam/session.c
	mkdir -p build
	$(CC) $(CPPFLAGS) $(CFLAGS) -Wall -Wextra -Werror -fPIC -shared $(LDFLAGS) -Wl,-z,relro,-z,now,-z,defs -o $@ $< -lpam -lsystemd

install: all
	$(INSTALL) -D -m 0755 build/pam_facial_unlock.so "$(DESTDIR)/usr/local/lib/facial-unlock/pam_facial_unlock.so"
	$(INSTALL) -D -m 0755 facial_unlock.py "$(DESTDIR)/usr/local/bin/facial-unlock"
	$(INSTALL) -D -m 0644 facial-unlock.desktop "$(DESTDIR)/usr/local/share/applications/facial-unlock.desktop"

check:
	/usr/bin/python3 -m unittest discover -s tests
