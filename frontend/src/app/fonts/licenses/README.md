# Bundled fonts

The server cannot download fonts at build time, so the files live here and load through `next/font/local` (`src/app/fonts.ts`).

| File | Source | License | Changes |
|---|---|---|---|
| `PretendardVariable.woff2` | Pretendard 1.309 (orioncactus/pretendard), copied from sop-archivist 2026-12-21 | SIL OFL 1.1, `Pretendard-OFL.txt` | none |
| `JetBrainsMono-latin-wght.woff2` | JetBrains Mono (Google Fonts v24, wght 100–800), file `files/jetbrains-mono-latin-wght-normal.woff2` of npm `@fontsource-variable/jetbrains-mono@5.3.1`, 2026-12-22 | SIL OFL 1.1, `JetBrainsMono-OFL.txt` | none (latin subset as published) |
