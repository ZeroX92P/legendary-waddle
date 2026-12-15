# KinoFlux — Kodi Addon & Repository

Saját Kodi video kiegészítő (`plugin.video.kinoflux`) és automatikus frissítést biztosító Kodi repozitórium (`repository.kinoflux`).

## Felépítés

- `plugin.video.kinoflux/` — A fő Kodi kiegészítő forráskódja
- `repository.kinoflux/` — A telepítő Kodi repozitórium (`KinoFlux` + automatikus `script.module.resolveurl` függőségi forrás)
- `zips/` — A Kodi által használt kész `.zip` csomagok, `addons.xml` és `addons.xml.md5`
- `scripts/build_repo.py` — Csomagoló script (helyben és GitHub Actions-ben is futtatható)
- `.github/workflows/build-repo.yml` — Automatikus build `main` ágra történő push esetén

## Első beállítás GitHubon

1. Hozz létre egy **publikus** GitHub repót (alapértelmezett ág: `main`).
2. A GitHub repó beállításaiban ellenőrizd:
   **Settings → Actions → General → Workflow permissions → Read and write permissions** (pipáld be, hogy az Action vissza tudja commitolni a kész `zips/` csomagokat).
3. Töltsd fel a projekt fájljait a `main` ágra (a `CHANGELOG.md`, `kodi.log` és a régi gyökér `.zip` fájlok a `.gitignore` miatt nem kerülnek fel).
4. Az első push után a **Build Kodi Repository** GitHub Action automatikusan:
   - behelyettesíti a `repository.kinoflux/addon.xml`-be a te GitHub `owner/repo` elérési utadat,
   - legenerálja a `zips/repository.kinoflux/repository.kinoflux-1.0.0.zip` és `zips/plugin.video.kinoflux/plugin.video.kinoflux-1.2.0.zip` csomagokat,
   - frissíti a `zips/addons.xml` és `zips/addons.xml.md5` fájlokat.

*(Ha már most be akarod írni a GitHub felhasználóneved/repóneved, a `repository.kinoflux/addon.xml`-ben cseréld le a `__GITHUB_OWNER__` és `__GITHUB_REPO__` értékeket, majd futtasd a `python scripts/build_repo.py` parancsot.)*

## Telepítés Kodiba

1. Töltsd le GitHubról a `zips/repository.kinoflux/repository.kinoflux-1.0.0.zip` fájlt (vagy a GitHub **Raw** linkről).
2. Kodiban: **Beállítások → Kiegészítők → Telepítés zip fájlból** → válaszd ki a `repository.kinoflux-1.0.0.zip`-et.
3. Ezután: **Telepítés repozitóriumból → KinoFlux Repository → Videó kiegészítők → KinoFlux → Telepítés**.
4. A `script.module.resolveurl` függőség automatikusan települ a `repository.kinoflux` beépített ResolveURL forrásából.

## Új verzió kiadása a jövőben

1. Módosítsd a kódot a `plugin.video.kinoflux/` mappában.
2. Növeld a `version="..."` számot a `plugin.video.kinoflux/addon.xml`-ben (pl. `1.2.1`).
3. Pushold a módosítást a `main` ágra — a GitHub Actions automatikusan frissíti a repót, a Kodi pedig észleli az új verziót.
