# Çeviri altyapısı (gettext) - G-18
#
#   make pot      : kaynaklardan .pot şablonunu üretir
#   make guncelle : mevcut .po dosyalarını şablona göre tazeler
#   make          : .po dosyalarını yerel/<dil>/LC_MESSAGES/ altına derler
#   make kur DESTDIR=... PREFIX=/usr : .mo dosyalarını sisteme kurar
#
# Kaynak koddaki dizeler Türkçedir; tr.po kimlik çevirisi olarak tutulur,
# en.po İngilizceye çevirir. Çeviri bulunamazsa arayüz Türkçe kalır.

ALAN      = pardus-ortam-kurucu
DILLER    = $(shell cat LINGUAS)
POT       = $(ALAN).pot
KOK       = ..
YEREL     = yerel
PREFIX   ?= /usr/local
DESTDIR  ?=

MO = $(foreach d,$(DILLER),$(YEREL)/$(d)/LC_MESSAGES/$(ALAN).mo)

.PHONY: all pot guncelle kur temizle kontrol

all: $(MO)

$(YEREL)/%/LC_MESSAGES/$(ALAN).mo: %.po
	@mkdir -p $(dir $@)
	msgfmt --check-format --output-file=$@ $<

# Python kaynakları ve Glade dosyaları iki ayrı geçişte taranır:
# xgettext dili dosya uzantısından anlıyor, başlatıcının uzantısı yok.
pot:
	cd $(KOK) && xgettext \
	    --files-from=po/POTFILES.in \
	    --directory=. \
	    --output=po/$(POT) \
	    --from-code=UTF-8 \
	    --language=Python \
	    --keyword=_ --keyword=N_ --keyword=C_:1c,2 \
	    --keyword=ngettext:1,2 \
	    --add-comments=ÇEVİRMEN \
	    --package-name=$(ALAN) \
	    --msgid-bugs-address=pardus-ortam-kurucu@ornek.invalid --no-wrap
	cd $(KOK) && xgettext \
	    --files-from=po/POTFILES.ui \
	    --directory=. \
	    --output=po/$(POT) \
	    --join-existing \
	    --from-code=UTF-8 \
	    --language=Glade \
	    --package-name=$(ALAN) --no-wrap
	@echo "$(POT) güncellendi"

guncelle: pot
	@for d in $(DILLER); do \
	    if [ -f $$d.po ]; then \
	        msgmerge --update --no-wrap --backup=none $$d.po $(POT); \
	    else \
	        msginit --no-translator --locale=$$d --input=$(POT) --output=$$d.po; \
	    fi; \
	done

kontrol:
	@for d in $(DILLER); do \
	    printf '%s: ' $$d; \
	    msgfmt --check --statistics --output-file=/dev/null $$d.po; \
	done

kur: all
	@for d in $(DILLER); do \
	    install -Dm644 $(YEREL)/$$d/LC_MESSAGES/$(ALAN).mo \
	        $(DESTDIR)$(PREFIX)/share/locale/$$d/LC_MESSAGES/$(ALAN).mo; \
	done

temizle:
	rm -rf $(YEREL)
