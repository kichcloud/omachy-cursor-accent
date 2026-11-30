# Omachy Cursor Accent

Bibata-курсор в цвете активной темы Omarchy. Один и тот же набор SVG собирается
в **Xcursor** (X11/XWayland/GTK/Qt) и **Hyprcursor** (Wayland/Hyprland), поэтому
указатель выглядит одинаково в Wayland и X11-приложениях.

## Установка

Рекомендуемый способ — через систему плагинов Omarchy:

```bash
omarchy plugin add https://github.com/kichcloud/omachy-cursor-accent.git --enable --yes
```

Omarchy клонирует репозиторий в `~/.config/omarchy/plugins/bibata-accent`,
проверит манифест и включит плагин. При загрузке shell service-компонент
`Service.qml` вызовет идемпотентный `bin/omachy-cursor-setup`: поставит хук
смены темы, зарегистрирует Lua-модуль, подготовит `xsettingsd` и соберёт курсор.
Повторные запуски ничего не меняют.

Ручной вариант (тот же setup без shell-сервиса):

```bash
git clone https://github.com/kichcloud/omachy-cursor-accent.git
cd omachy-cursor-accent
./install.sh
```

Плагин использует только `~/.config` и `~/.local` — `sudo` не нужен. При
установке при необходимости скачивается пользовательский `xsettingsd`; архив
принимается только после проверки подписи Arch ключом из `/etc/pacman.d/gnupg`
(или SHA256 из `pacman -Si`).

Требования: Python 3.11+, `rsvg-convert`, `hyprctl`, `gsettings`,
`hyprcursor-util` (опционально), интернет при первой сборке (исходники Bibata
v2.0.7 проверяются по SHA256). Офлайн-вариант — `source_dir` в конфиге.

## Что делает

- берёт `accent`, `background`, `darker_background` из `colors.toml` активной
  темы и перекрашивает SVG Bibata, включая «значковые» цвета;
- пересобирает тему `Bibata-Accent` при каждой смене темы (обычно ~2 с) и
  применяет её через `hyprctl setcursor`, `XCURSOR_*`, GSettings и `xsetroot`;
- держит симлинк `~/.local/share/icons/default` и имена `Bibata-Accent-A/B`,
  чтобы приложения видели смену темы как реальное изменение значения;
- публикует имя темы в XSETTINGS — это нужно для Steam (см. конец).

Настройки — `~/.config/omarchy/plugins/bibata-accent/config.toml`:

| Ключ | По умолчанию | Назначение |
|---|---|---|
| `variant` | `modern` | `modern` или `original` |
| `hand` | `left` | `left` или `right` |
| `size` | `24` | размер (`XCURSOR_SIZE` сессии важнее) |
| `xcursor_sizes` | `[24,36,48]` | размеры в Xcursor |
| `animation_frames` | `12` | кадров анимации Xcursor (в Hyprcursor — все) |
| `fill` / `outline` / `shadow` | `accent` / `dark_background` / `darker_background` | ключи из `colors.toml` |
| `source_dir` | `""` | локальные исходники Bibata вместо загрузки |
| `hyprcursor` | `false` | собирать нативный Wayland-формат (`.hlc`). По умолчанию выключен: если сгенерированный `.hlc` не загружается, Hyprland может упасть при старте; надёжнее Xcursor-вариант |

Команды:

```bash
~/.config/omarchy/plugins/bibata-accent/bin/bibata-accent apply      # пересобрать при изменении и применить
~/.config/omarchy/plugins/bibata-accent/bin/bibata-accent build --force
~/.config/omarchy/plugins/bibata-accent/bin/bibata-accent status
~/.config/omarchy/plugins/bibata-accent/bin/bibata-accent config
~/.config/omarchy/plugins/bibata-accent/bin/bibata-accent apply --refresh
```

`--refresh` переключает публичное имя `Bibata-Accent-A/B` и повторно публикует
его без пересборки — полезно, если приложение (например, Steam) закешировало
курсор, а цвета темы не менялись.

Окно скрытия указателя при живом применении можно подстроить переменной
`OMACHY_CURSOR_REFRESH_WINDOW` (секунды, по умолчанию `0.12`). Значение `0.55`
возвращает прежнее консервативное поведение, если курсор не обновляется.

Удаление через Omarchy:

```bash
omarchy plugin remove bibata-accent --yes
```

Штатное удаление само по себе не запускает uninstall-скрипты, поэтому плагин
ставит пользовательский systemd-watcher: когда каталог плагина исчезает, он
вызывает полную очистку — хук, Lua-модуль, env, `xsettingsd`, тему и симлинки,
а также возвращает прежние настройки курсора. Ручной вариант — `./uninstall.sh`
из репозитория; он использует тот же скрипт очистки.

## Как устроено

Собственный писатель Xcursor и декодер PNG (без `xcursorgen`), параллельный
рендер SVG, атомарная подмена каталога темы через `renameat2`. Перекраска
стартует по событию `config.reloaded` Hyprland, а не в конце detached-цепочки
хуков Omarchy — поэтому цвет меняется быстро. Поскольку это событие может
пройти до загрузки пользовательских Lua-модулей, курсор дополнительно
применяется из штатного хука Omarchy `post-boot.d` через `apply --refresh`.
Поздний `theme-set` хук работает в режиме `--if-changed` и не скрывает курсор
повторно.

Compositor получает **реальное** имя `Bibata-Accent`; алиасы A/B остаются
только в GSettings/XSETTINGS для сброса кэша приложений. В Hyprland принудительно
выключаются `cursor.enable_hyprcursor` и `cursor.sync_gsettings_theme`, чтобы
он не подменял курсор алиасом. Перед применением плагин проверяет, что файлы
темы не обнулились после нечистого завершения системы, и при необходимости
пересобирает их.

## Фикс для Steam — НЕ УДАЛЯТЬ

Steam использует встроенный Chromium (CEF) и держит курсор в своём кэше.
Перезаписать его стандартными способами извне не получается:

- `XFixesChangeCursorByName` не работает — курсор Steam **неименованный**;
- внешний `XDefineCursor` XWayland не подхватывает;
- CEF не слушает GSettings;
- CSS-курсор через CDP даёт дубликаты или исчезновение указателя.

Рабочий механизм: пользовательский `xsettingsd` публикует
`Gtk/CursorThemeName` и чередует `Bibata-Accent-A` / `Bibata-Accent-B` при
смене темы. CEF видит смену имени, сбрасывает кэш, и при **следующем реальном
движении мыши** берёт курсор из перезаписанных файлов с новым акцентом.
Проверено на практике.

Идентификатор закреплённого исправления:
`XSETTINGS_FIX_ID = omarchy-bibata-accent/xsettings-cursor-refresh/v1`
(в `bin/bibata-accent`). Регрессионный тест
`tests/test_core.py::test_xsettings_fix_is_pinned` ловит случайное удаление
этой логики. **Не трогайте `ensure_xsettings()`, `~/.local/bin/xsettingsd`,
`~/.config/xsettingsd/xsettingsd.conf` и этот тест.** Без них курсор внутри
уже запущенного Steam снова останется старого цвета до перезапуска клиента.

Ограничение: SDL-игры и приложения, не слушающие XSETTINGS, всё равно требуют
перезапуска. Чёрный курсор у края окна — resize-курсор Hyprland, отдельный
слой XWayland.

Код плагина — MIT. SVG Bibata — GPL-3.0-or-later.
