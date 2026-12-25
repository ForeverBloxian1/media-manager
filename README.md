# media-manager

Download video and audio from links and convert media files, from your terminal.

```
media-manager "https://www.youtube.com/watch?v=..." mp3
media-manager convert song.wav mp3
```

Downloads work with YouTube, TikTok, X, Instagram, SoundCloud, Twitch, Bandcamp and [many other sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md), plus direct links to media files.

## Install

**Linux and macOS**

```
curl -fsSL https://raw.githubusercontent.com/ForeverBloxian1/media-manager/main/install.sh | sh
```

**Windows** (in PowerShell)

```
irm https://raw.githubusercontent.com/ForeverBloxian1/media-manager/main/install.ps1 | iex
```

You don't need admin rights. The installer sets up everything the tool needs, including Python and ffmpeg, and takes up about 650 MB. On macOS, ffmpeg comes from [Homebrew](https://brew.sh), so install that first.

Don't use `pip install media-manager`. That's a different project with the same name.

## Download

```
media-manager LINK [FORMAT] [options]
```

Put links in quotes, because terminals treat characters like `&` and `?` specially.

| Command | What it does |
|---|---|
| `media-manager "LINK" mp3` | Download as mp3 |
| `media-manager "LINK"` | Download in your default format |
| `media-manager "LINK" "LINK" mp4` | Download several links |
| `media-manager "LINK" mp4 --quality 720` | Limit the video quality |
| `media-manager "LINK" mp3 --quality 192` | Set the audio bitrate |
| `media-manager "LINK" mp3 --to ~/Desktop` | Save somewhere else just this once |
| `media-manager "LINK" mp3 --playlist` | Download a whole playlist |
| `media-manager "LINK" --browser firefox` | Use your sign-in from a browser |

`mp4` and `mov` download up to 1080p and are made to play on almost anything. Use `--quality 4k` or `--quality best` to go higher. `mkv` and `webm` always get the best quality available unless you set a limit.

### Where downloads go

Downloads go to your Downloads folder until you change it.

| Command | What it does |
|---|---|
| `media-manager folder` | Show the current folders |
| `media-manager folder ~/Media` | Save all downloads here |
| `media-manager folder audio ~/Music` | Save audio here |
| `media-manager folder video ~/Videos` | Save video here |
| `media-manager folder reset` | Go back to Downloads |

### Sites that need an account

Some sites, including Reddit and Vimeo, may only work when you're signed in. Sign in with your normal browser, then add its name:

```
media-manager "LINK" mp4 --browser firefox
```

This also works with Chrome, Edge, Brave and others. The tool reads that browser's cookies on your computer and only uses them to download from the site.

## Convert

```
media-manager convert FILE FORMAT [options]
```

| Command | What it does |
|---|---|
| `media-manager convert song.wav mp3` | Save `song.mp3` next to the original |
| `media-manager convert clip.mov new.mp4` | Pick the new name yourself |
| `media-manager convert *.wav mp3` | Convert several files |
| `media-manager convert clip.mp4 mp3` | Take the audio out of a video |
| `media-manager convert clip.mp4 gif` | Turn a video into a gif |
| `media-manager convert clip.mp4 mp4 --quality 720` | Shrink a video |
| `media-manager convert photo.png jpg --quality 80` | Set the image quality |
| `media-manager convert song.wav mp3 --to ~/Music` | Save somewhere else |

The original file is never changed or deleted. You can convert almost any video or audio file, plus common images. HEIC photos aren't supported yet.

Subtitles aren't kept when converting videos.

## Formats

| Type | Formats |
|---|---|
| Audio | `mp3`, `ogg`, `wav`, `flac`, `m4a`, `opus` |
| Video | `mp4`, `mov`, `mkv`, `webm` |
| Images (converting only) | `jpg`, `png`, `webp`, `gif` |

Going from a compressed format like `mp3` to `wav` or `flac` doesn't improve the sound. It only makes the file bigger. The same goes for downloads, since most sites only offer compressed audio.

Existing files are never overwritten. A second copy is saved as `Name (2).mp3`.

## Other commands

| Command | What it does |
|---|---|
| `media-manager default mp3` | Change the default download format |
| `media-manager config` | Show your settings |
| `media-manager formats` | List the formats |
| `media-manager update` | Update the tool |
| `media-manager doctor` | Check that everything works |
| `media-manager uninstall` | Remove the tool and its settings |

## If something doesn't work

1. Run `media-manager update`. Sites change often, and updates usually fix it.
2. Run `media-manager doctor --fix`.
3. Still stuck? [Open an issue](https://github.com/ForeverBloxian1/media-manager/issues) with the command and what it printed. For downloads, add `--verbose` first to get more detail.

Copy protected (DRM) media, live streams that are still running, and image downloads aren't supported.

## Development

```
git clone https://github.com/ForeverBloxian1/media-manager
cd media-manager
uv run pytest
```

Running `./install.sh` or `.\install.ps1` from the cloned folder installs that copy.

## Credits

Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org).

Only download things you have the right to download.

## License

[MIT](LICENSE)
