# Compared to other plugins

[Back to the README](../README.md)

All of them tackle the same issue ([beetbox/beets#1498](https://github.com/beetbox/beets/issues/1498)); they make
different trade-offs.

## firstreleasedate (this plugin)

* **Date source:** the recording's `first-release-date` (+ remix/edit source).
* **Extra requests on import:** none (version links: 1 per compilation track; `acoustid: adopt`: a search, AcoustID
  and release browses per suspect track).
* **Changes `year`/DATE:** never.
* **Unmerged older duplicates:** flags them, lists evidence (`--candidates`); optional adoption via AcoustID + title.
* **Status:** maintained, beets 2.14+.

## [oldestdate](https://github.com/kernitus/beets-oldestdate)

* **Date source:** oldest date among the recordings of the **work** (several approaches in forks).
* **Extra requests on import:** several per track.
* **Changes `year`/DATE:** optional.
* **Unmerged older duplicates:** yes, via the work – can also pick up re-recordings, live or cover versions.
* **Status:** original last active 2023 (beets 1.6); active forks.

oldestdate (and its forks by djhibee and MacGyverr) goes through the work, so it also finds an older recording that
MusicBrainz has not merged yet – the case this plugin only flags. The price is many requests per track and a risk of
too-early dates where the same work was recorded again (re-recordings, live versions with missing attributes,
classical works). If you want `year` itself rewritten, oldestdate does that and this plugin won't.

## [recordingdate](https://github.com/tweitzel/beets-recordingdate)

* **Date source:** oldest release of the recording + linked recordings.
* **Extra requests on import:** several per track.
* **Changes `year`/DATE:** optional.
* **Unmerged older duplicates:** partly, via links.
* **Status:** abandoned by its author.

recordingdate pioneered the idea and the `recording_*` fields; its author points to oldestdate today.

## [yearfixer](https://github.com/adamjakab/BeetsPluginYearFixer)

* **Date source:** first release date from MusicBrainz, else the **mean** year of album/artist.
* **Extra requests on import:** no import hook (command only).
* **Changes `year`/DATE:** yes (`year`, `original_year`).
* **Unmerged older duplicates:** no.
* **Status:** last active 2024.

yearfixer fills gaps in `year`/`original_year` library-wide; its fallback averages years of neighbouring tracks,
which is useful for sorting but not a release date.

## In short

This plugin is the conservative choice: the date MusicBrainz states for exactly the recording you have, checked for
plausibility, with a work list to make MusicBrainz better where that date is wrong.
