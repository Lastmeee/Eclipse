# Eclipse

Лёгкий open-source центр управления для игровых ноутбуков **ASUS TUF и ROG** под **Windows** (.NET 9 + WPF) и **Linux** (нативный порт `EclipseLinux` на GTK 4 + Libadwaita + `asusd`).

[![Latest Release](https://img.shields.io/github/v/release/Lastmeee/Eclipse?color=F20D2F&label=Download%20Eclipse&style=for-the-badge)](https://github.com/Lastmeee/Eclipse/releases/latest) [![License: MIT](https://img.shields.io/github/license/Lastmeee/Eclipse?color=262630&label=License&style=for-the-badge)](LICENSE)

### Скачать готовую сборку (`Release v2.3.0`)
- **[`Eclipse.exe` (~3.5 МБ)](https://github.com/Lastmeee/Eclipse/releases/latest/download/Eclipse.exe)** — компактный однофайловый запуск для Windows (требуется [.NET 9 Desktop Runtime x64](https://dotnet.microsoft.com/download/dotnet/9.0)).
- **[`Eclipse-Standalone-win-x64.exe` (~72 МБ)](https://github.com/Lastmeee/Eclipse/releases/latest/download/Eclipse-Standalone-win-x64.exe)** — полностью автономный файл для Windows (работает без установки .NET).
- **[`Eclipse-Linux.tar.gz`](https://github.com/Lastmeee/Eclipse/releases/latest/download/Eclipse-Linux.tar.gz)** — нативная версия для Linux (`EclipseLinux + EclipsePeripherals`).

---

## Возможности

### Обзор и телеметрия (`Overview`)
- **Тройные индикаторы телеметрии (`dGPU`, `iGPU`, `CPU`)** + живой график температур (`ThermalChart`), данные об использовании ОЗУ, температуре SSD, оборотах вентиляторов и питании (сеть / батарея) на базе **LibreHardwareMonitorLib** и ASUS **ATKACPI** (`DSTS`).
- **Режимы производительности**: `Silent`, `Balanced`, `Turbo` и `Manual` — с синхронизацией системных схем электропитания Windows.
- **Режимы видеокарты** *(при поддержке конкретной моделью)*:
  - `Eco` — отключает дискретную видеокарту с предварительным безопасным освобождением NVML / сенсоров во избежание сбоев драйвера.
  - `Standard` — гибридный режим MSHybrid / Advanced Optimus.
  - `Optimized` — автоматический переход в `Eco` от батареи и `Standard` от сети.
  - `Ultimate` — прямой вывод на dGPU через аппаратный MUX-переключатель (`DevGpuMux`).
- **Экран и батарея**: переключение частоты обновления экрана (`ChangeDisplaySettingsEx`), `Panel Overdrive` и лимит заряда аккумулятора (`40%–100%`).

### Производительность и кривые вентиляторов (`Performance / Fans`)
- **Лимиты мощности процессора (TDP)**:
  - **AMD Ryzen**: `SPL` (длительный), `sPPT` (2-минутный буст) и `fPPT` (пиковый буст).
  - **Intel Core**: автоматическое переключение на `PL1 (Sustained)` / `PL2 (Turbo Boost)` и пропуск неподдерживаемого вызова `fPPT`.
- **Интерактивные 8-точечные кривые вентиляторов**: настройка кривых для **CPU**, **GPU** и **среднего вентилятора (`Mid Fan`)** на 3-вентиляторных шасси ROG, а также быстрые пресеты `Quiet`, `Default` и `MaxCool`.

### Подсветка Aura и темы оформления (`Aura & Themes`)
- **Темы интерфейса**: **Blood Moon** (*Crimson Eclipse*), **Sumi-e Mist** (*Silver Lunar Ink*) и **Crimson Field** (*Scarlet Horizon*) с динамическим свечением рамки окна.
- **Эффекты клавиатуры**: `Static`, `Breathing`, `ColorCycle`, `Strobing` и **`ThermalReactive`** (плавное изменение цвета клавиатуры от температуры CPU с защитой от лишних повторных пакетов в EC).
- **Аппаратные бэкенды подсветки**:
  - **TUF ACPI** (`0x00100056` и резервный протокол v2 `0x0010005A`) + управление яркостью (`0x00050021`) + состояния при загрузке/работе/сне (`0x00100057` с автооткатом, если EC отклоняет save-бит).
  - **ROG USB HID** (64-байтные feature-репорты `0x5D` через ASUS VID `0x0B05`).
- **Интерактивный превью-виджет клавиатуры**: автоматический выбор между **полноразмерной раскладкой на 100 клавиш (с NumPad)** и **компактной на 77 клавиш** (`TUF A14`, `Zephyrus G14/G16/M16`, `Flow X13/X16/Z13`).

### Сценарии, горячие клавиши и системный трей (`Scenarios & System`)
- **Сценарии по процессам**: привязка исполняемых файлов (например, игр) к автоматическому переключению режима производительности, темы и частоты экрана.
- **Настраиваемая двухцветная палитра интерфейса (`Appearance / Palette`)**: выбор **основного цвета** (фон окна, карточек и поверхностей с адаптивным контрастным текстом для тёмных и светлых тем) и **акцентного цвета** (кнопки, активные вкладки, слайдеры, кольца телеметрии, графики и свечения) через нативный WPF HSV/RGB-пикер, HEX-ввод и 6 готовых пресетов.
- **Перехват клавиши Armoury Crate / M4**: прослушивание событий WMI и HID для быстрого открытия или разворачивания окна Eclipse.
- **Кастомное тёмное меню трея и диагностика**: сворачивание в трей, всплывающий мини-виджет (`TrayMenuWindow`) со скрытием отключённого dGPU, опция автозапуска с Windows (`--minimized`) и выгрузка отчёта `diagnostics.txt`.

---

## Совместимость с моделями ASUS TUF и ROG

При запуске Eclipse считывает модель и процессор через WMI/SMBIOS, опрашивает регистры `\\.\ATKACPI` (`DSTS`) и USB HID (`0x0B05`), автоматически подстраивая интерфейс и доступные лимиты:

| Серия / платформа | Автоопределяемые возможности |
|---|---|
| **ASUS TUF Gaming** (`A14`, `A15`, `A16 Advantage`, `A18`, `F15`, `F16`, `Dash`) | TUF ACPI RGB v1/v2, откат save-бита состояния клавиатуры, корректная работа AMD Advantage dGPU (`RX`-серия) и iGPU, компактная 77-клавишная раскладка для `A14` |
| **ASUS ROG** (`Strix`, `SCAR`, `Zephyrus`, `Flow`) | Повышенные лимиты питания AMD/Intel, USB HID Aura (`0x5D`), 3-й вентилятор (`DevMidFanCurve`) при наличии в прошивке, компактная 77-клавишная раскладка для `G14`/`G16`/`M16`/`Flow` |
| **Другие ноутбуки / без ATKACPI** | Безопасный переход в режим **симуляции UI** без ошибок и падений |

> Конфигурация сохраняется локально в `%LocalAppData%\EclipseCommand\config.json`.

---

## Структура репозитория

```text
├── EclipseCommand.sln
├── EclipseCommand/
│   ├── EclipseCommand.csproj      # Приложение .NET 9 WPF x64 (AssemblyName: Eclipse)
│   ├── app.manifest               # PerMonitorV2 DPI и манифест asInvoker
│   ├── Models/HardwareModels.cs   # Режимы, кривые, темы, возможности железа и конфиг
│   ├── Services/
│   │   ├── AsusAcpiService.cs     # ATKACPI DeviceIoControl, HID Aura и горячие клавиши
│   │   ├── HardwareMonitorService.cs
│   │   ├── PowerAndConfigService.cs
│   │   ├── ThemePaletteService.cs # Генератор двухцветной палитры и замороженных кистей
│   │   └── DisplayService.cs
│   ├── Controls/                  # TelemetryRing, ThermalChart, FanCurveEditor, TufKeyboardControl, LunarBannerArt, EclipseColorPicker
│   ├── ViewModels/MainViewModel.cs
│   ├── MainWindow.xaml(.cs)
│   └── TrayMenuWindow.xaml(.cs)
└── Eclipse.Tests/
    ├── Eclipse.Tests.csproj       # Набор xUnit-тестов совместимости и эмуляций
    ├── CompatibilityTests.cs      # Классификация моделей, декодеры ACPI, тест на текущем ПК
    ├── EmulationAndUiTests.cs     # Сквозные эмуляции TUF/ROG и жизненного цикла WPF UI
    ├── MockAcpiTransport.cs       # Эмулятор ATKACPI / HID Aura в памяти
    └── WpfTestHost.cs             # Единый STA Dispatcher-хост для UI-тестов
```

---

## Системные требования

- **Windows 10 / Windows 11** (64-bit)
- **.NET 9 SDK** (для сборки из исходников) или **.NET 9 Desktop Runtime (x64)** (для запуска готового `.exe`)
- Установленный драйвер **ASUS System Control Interface** (для живого управления через `\\.\ATKACPI`)

---

## Как правильно запускать

### 1. Для полной телеметрии CPU (рекомендуется — от имени администратора)
Windows блокирует доступ к датчикам ядра/SMU/MSR процессора без повышенных прав. При запуске с обычными правами (`Standard User`) управление режимами ASUS, dGPU/iGPU, вентиляторами, частотой экрана и подсветкой Aura **работает**, но **температура (`°C`), ватты (`W`) и частоты (`GHz`) процессора будут отображаться как `--`**.

Чтобы работали абсолютно все датчики (включая `CPU Thermal Curve`):
- Нажмите красную кнопку **`Restart as Admin`** в правом нижнем углу открытого окна Eclipse и подтвердите UAC, **или**
- Запустите `Eclipse.exe` через **ПКМ -> Запуск от имени администратора** (можно также закрепить это в *Свойства файла -> Совместимость -> Запускать эту программу от имени администратора*).

### 2. Обычный запуск и запуск в трей
- Двойной клик по `Eclipse.exe` запускает приложение без запроса UAC (`asInvoker`).
- Параметр `--minimized` запускает Eclipse сразу свёрнутым в системный трей (автоматически используется при включённой опции автозапуска с Windows).

---

## Сборка, тесты и публикация

Клонирование репозитория:

```powershell
git clone https://github.com/Lastmeee/Eclipse.git
cd Eclipse
```

### Запуск модульных тестов, проверок совместимости и эмуляций

```powershell
dotnet test EclipseCommand.sln -c Debug
```

### Быстрая сборка одним файлом (`build.bat`)

Для локальной сборки в один `Eclipse.exe` прямо в папку `Release\` в корне репозитория запустите:

```powershell
.\build.bat
```

Для полностью автономной сборки (без требования .NET 9 Runtime):

```powershell
.\build.bat standalone
```

Или вручную через CLI:

```powershell
dotnet publish EclipseCommand\EclipseCommand.csproj -c Release -r win-x64 --no-self-contained -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -o Release
```

Готовый файл появится по пути `Release\Eclipse.exe`.

---

## Поддержка Linux (`EclipseLinux`)

В версии **v2.0.0** добавлен нативный порт **EclipseLinux** на Python 3 + **GTK 4** + **Libadwaita** + **Cairo** с интерфейсом на русском языке.

### Возможности на Linux
- **Телеметрия в реальном времени**: температура и загрузка (`%`) для `CPU`, `dGPU`, `iGPU`, история температур, ОЗУ, NVMe, обороты вентиляторов и мощность заряда/разряда батареи (`hwmon`, `nvidia-smi`, `psutil`).
- **Режимы питания и GPU**: профили `Тихий` / `Баланс` / `Турбо`, режимы `Эко` / `Стандарт` / `Оптимальный` / `Ultimate` через `asusd` / `asusctl`.
- **Процессор и видеокарта**: лимиты TDP для AMD Ryzen (`SPL` / `sPPT` / `fPPT` через `ryzenadj`), ограничение частоты NVIDIA (`nvidia-smi -lgc/-rgc`) и 8-точечный редактор кривых вентиляторов CPU/GPU.
- **Экран и батарея**: переключение частоты обновления (`kscreen-doctor`), `Panel Overdrive` и лимит заряда батареи (`40%–100%`).
- **Подсветка Aura и темы**: `Статика`, `Дыхание`, `Цикл цветов`, `Стробоскоп`, `По температуре` (через `asusctl` и `kbd_rgb_mode` sysfs), анимированное превью клавиатуры и 6 тем Eclipse.
- **Трей, автозапуск и клавиша Armoury Crate**: системный трей (`StatusNotifierItem`), сворачивание по `✕`, привязка аппаратной клавиши в KDE (`KGlobalAccel`) и встроенный помощник Polkit + udev для работы без постоянного ввода пароля.
- **Вкладка «Периферия» и поддержка мыши Redragon M808-KS Storm Pro (`v2.1.0`)**: изолированный модуль `EclipsePeripherals/`, частота опроса (`125–1000 Гц`), режимы и цвета DPI (`100–16000`, 1–5 ступеней), RGB-подсветка с живым Cairo-превью, отображение заряда батареи на «Обзоре», синхронизация с Aura клавиатуры, автобэкап EEPROM и правило udev (`70-eclipse-mouse.rules`).
- **Вкладка «Профиль» (`v2.2.0`)**: ручной выбор и редактор профилей производительности (`Повседневный`, `Dota 2`, `Fortnite (EAC)`, `Dying Light / Сюжетки AAA` + пользовательские в `~/.config/eclipse-linux/profiles.json`) с автоматическим пропуском `ryzenadj` на EAC-ядре.
- **Андервольтинг/разгон GPU (NVML) и лимиты ASUS WMI (`v2.2.0`)**: root-хелпер `eclipse-gpu-tune` (оффсеты ядра и GDDR7 памяти, потолок частоты), управление `nv_dynamic_boost` (`+5…+25 Вт`) и `nv_temp_target` (`75…87 °C`) с автоприменением при загрузке через `eclipse-gpu-limits.service`, диагностика `ryzen_smu` / EAC-ядра и прав `hidraw` для мыши.
- **Клавиатура ARDOR GAMING Immortality mini (`v2.3.0`)**: нативная поддержка `0416:b23c` (Winbond/Nuvoton NUC121, `0xFF1B:0x91`) во вкладке «Периферия» — режимы RGB-подсветки и поклавишное рисование с живым Cairo-превью (68 кл. / 61 кл.), аппаратные бинды и слои `Default`/`FN1`, игровой режим `Win-Lock`, живая запись и редактор аппаратных макросов (до 9 слотов в памяти), профили с импортом/экспортом JSON, синхронизация с Aura и правило udev (`70-eclipse-keyboard.rules`).

### Требования и установка на Linux
- `asusctl` / `asusd`, Python 3, `python-gobject` (`GTK 4.0`, `Adw 1`), `python-cairo`, `python-psutil`
- Опционально: `ryzenadj`, `nvidia-smi`, `kscreen-doctor` (KDE Plasma Wayland)

```bash
git clone https://github.com/Lastmeee/Eclipse.git
cd Eclipse
./EclipseLinux/install.sh
eclipse
```

---

## Дисклеймер

Прямая запись в ACPI (`DEVS`/`DSTS`), изменение лимитов питания (`SPL`/`sPPT`/`fPPT`, `PL1`/`PL2`), переключение GPU Eco/MUX и пользовательские кривые вентиляторов напрямую управляют параметрами прошивки ноутбука. Используйте разумные значения и тестируйте настройки постепенно на своей модели.

---

## Лицензия

Проект распространяется под лицензией **MIT** — исходный код можно свободно использовать, изменять и распространять при условии сохранения уведомления об авторских правах (`Copyright (c) 2026 Lastmeee`). Официальный текст лицензии находится в файле [`LICENSE`](LICENSE).
