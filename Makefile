PREFIX  ?= /usr
DESTDIR ?=
LIBDIR  := $(PREFIX)/lib/dellruggedcc
SHARE   := $(PREFIX)/share
# Commit this install is built from, recorded for the in-app update check.
COMMIT  ?= $(shell git rev-parse HEAD 2>/dev/null)

.PHONY: install uninstall test demo

test:
	python3 -m pytest -q tests

demo:
	python3 -m dellruggedcc --demo

install:
	install -d $(DESTDIR)$(LIBDIR)/dellruggedcc/ui
	install -m644 dellruggedcc/*.py $(DESTDIR)$(LIBDIR)/dellruggedcc/
	install -m644 dellruggedcc/ui/*.py $(DESTDIR)$(LIBDIR)/dellruggedcc/ui/
	install -d $(DESTDIR)$(LIBDIR)/dellruggedcc/fonts
	install -m644 dellruggedcc/fonts/* $(DESTDIR)$(LIBDIR)/dellruggedcc/fonts/
	# The root helper is installed twice so polkit can apply a stricter rule to BIOS writes.
	install -m755 dellruggedcc/helper.py $(DESTDIR)$(LIBDIR)/drcc-helper
	install -m755 dellruggedcc/helper.py $(DESTDIR)$(LIBDIR)/drcc-bios-helper
	printf '%s\n' "$(COMMIT)" > $(DESTDIR)$(LIBDIR)/COMMIT
	install -d $(DESTDIR)$(PREFIX)/bin
	printf '#!/bin/sh\nPYTHONPATH="%s$${PYTHONPATH:+:$$PYTHONPATH}" exec python3 -m dellruggedcc "$$@"\n' \
		"$(LIBDIR)" > $(DESTDIR)$(PREFIX)/bin/dellruggedcc
	chmod 755 $(DESTDIR)$(PREFIX)/bin/dellruggedcc
	install -d $(DESTDIR)$(SHARE)/polkit-1/actions
	sed 's|@LIBDIR@|$(LIBDIR)|g' data/io.github.dellruggedcc.policy.in \
		> $(DESTDIR)$(SHARE)/polkit-1/actions/io.github.dellruggedcc.policy
	install -Dm644 data/io.github.dellruggedcc.desktop $(DESTDIR)$(SHARE)/applications/io.github.dellruggedcc.desktop
	install -Dm644 data/dellruggedcc.svg $(DESTDIR)$(SHARE)/icons/hicolor/scalable/apps/dellruggedcc.svg
	install -Dm644 data/dellruggedcc-buttons.service $(DESTDIR)$(PREFIX)/lib/systemd/user/dellruggedcc-buttons.service
	install -Dm644 data/49-dellruggedcc.rules.example $(DESTDIR)$(SHARE)/doc/dellruggedcc/49-dellruggedcc.rules.example

uninstall:
	rm -f $(DESTDIR)$(LIBDIR)/dellruggedcc/ui/*.py $(DESTDIR)$(LIBDIR)/dellruggedcc/*.py \
		$(DESTDIR)$(LIBDIR)/dellruggedcc/fonts/* \
		$(DESTDIR)$(LIBDIR)/drcc-helper $(DESTDIR)$(LIBDIR)/drcc-bios-helper $(DESTDIR)$(LIBDIR)/COMMIT \
		$(DESTDIR)$(PREFIX)/bin/dellruggedcc \
		$(DESTDIR)$(SHARE)/polkit-1/actions/io.github.dellruggedcc.policy \
		$(DESTDIR)$(SHARE)/applications/io.github.dellruggedcc.desktop \
		$(DESTDIR)$(SHARE)/icons/hicolor/scalable/apps/dellruggedcc.svg \
		$(DESTDIR)$(PREFIX)/lib/systemd/user/dellruggedcc-buttons.service \
		$(DESTDIR)$(SHARE)/doc/dellruggedcc/49-dellruggedcc.rules.example
