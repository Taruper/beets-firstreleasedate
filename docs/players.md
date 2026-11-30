# Players

[Back to the README](../README.md)

The plugin writes two tags per track: `ORIGINAL_RECORDING_FIRSTRELEASEDATE` (only for remixes, edits and adopted
dates) and `RECORDING_FIRSTRELEASEDATE`. A player that should show the song year reads the first, else the second.

* **Navidrome** (and its clients: Symfonium, Feishin, …): yes – `navidrome.toml`, full rescan afterwards (see below).
* **foobar2000, MusicBee:** yes – custom columns reading the tags.
* **Jellyfin, Plex, Kodi, Symfonium local mode:** no – they only read the standard date tags per album.

## Navidrome

```toml
[Tags.RecordingDate]
Aliases = [
  'original_recording_firstreleasedate',
  'txxx:original_recording_firstreleasedate',
  '----:com.apple.itunes:original_recording_firstreleasedate',
  'recording_firstreleasedate',
  'txxx:recording_firstreleasedate',
  '----:com.apple.itunes:recording_firstreleasedate',
]

[Tags.ReleaseDate]
Aliases = [
  'tdrl', 'releasedate', '©day', 'wm/year',
  'year', 'tdrc', 'date', 'icrd',
]
```

The first alias found wins; without either tag Navidrome falls back to the album's original date (so a 1993 CD of a
1973 album shows 1973 per song instead of 1993), and the release date (DATE) stays available as "release date".

## Jellyfin, Plex, Kodi

Reaching them would mean overwriting DATE/ORIGINALDATE per track, which breaks album dates there, so the plugin
deliberately does not do that.
