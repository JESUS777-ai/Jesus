Verified Scripture corpus installation
======================================

The full World English Bible Updated (WEBU) corpus is installed automatically
before each production build by scripts/install-scripture.mjs.

Source dataset:
https://github.com/ringletech/webu-open-bible
Official translation source:
https://ebible.org/find/details.php?id=engwebu

Edition: WEBU, updated through 2025-10-28 according to the dataset source.
License: the dataset repository declares CC0 for its data; the WEBU text is
public domain. "World English Bible" is an eBible.org trademark. Preserve the
edition label and do not silently modify verse wording.

Expected count: 31,098 verses.
Pinned SHA-256 of source JSON:
9ea9afde1fbcdf521025a56c055c738c87d357bf6874f66f240d583afda94d3f

The installer fails the build if the checksum, edition marker, verse count,
reference uniqueness, UTF-8 JSON shape, or Genesis/Revelation boundary checks
do not match. The generated data/scripture.json is a build artifact and is
not manually edited. Scripture annotations remain in the separate journal.
