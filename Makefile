CC ?= cc
CFLAGS ?= -O2
DESTDIR ?=
INSTALL ?= install
EXTENSION = facial-unlock@lucascardev

.PHONY: all install check deb

all: build/pam_facial_unlock.so

build/pam_facial_unlock.so: pam/session.c
	mkdir -p build
	$(CC) $(CPPFLAGS) $(CFLAGS) -Wall -Wextra -Werror -fPIC -shared $(LDFLAGS) -Wl,-z,relro,-z,now,-z,defs -o $@ $< -lpam -lsystemd

deb: all check
	bash packaging/build.sh

install: all
	$(INSTALL) -D -m 0755 build/pam_facial_unlock.so "$(DESTDIR)/usr/lib/facial-unlock/pam_facial_unlock.so"
	$(INSTALL) -D -m 0755 facial_unlock.py "$(DESTDIR)/usr/bin/facial-unlock"
	$(INSTALL) -D -m 0644 facial-unlock.desktop "$(DESTDIR)/usr/share/applications/facial-unlock.desktop"
	$(INSTALL) -D -m 0644 docs/facial-unlock.svg "$(DESTDIR)/usr/share/icons/hicolor/scalable/apps/facial-unlock.svg"
	$(INSTALL) -D -m 0644 pam/policy.py "$(DESTDIR)/usr/lib/facial-unlock/policy.py"
	$(INSTALL) -D -m 0644 pam/facial-unlock.conf "$(DESTDIR)/usr/lib/tmpfiles.d/facial-unlock.conf"
	$(INSTALL) -D -m 0644 gnome-extension/metadata.json "$(DESTDIR)/usr/share/gnome-shell/extensions/$(EXTENSION)/metadata.json"
	$(INSTALL) -D -m 0644 gnome-extension/extension.js "$(DESTDIR)/usr/share/gnome-shell/extensions/$(EXTENSION)/extension.js"
	$(INSTALL) -D -m 0644 gnome-extension/stylesheet.css "$(DESTDIR)/usr/share/gnome-shell/extensions/$(EXTENSION)/stylesheet.css"

check:
	/usr/bin/python3 -m unittest discover -s tests
