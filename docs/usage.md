# Burn-in and editor import guide

How to get captions made by `caption-forge` onto a video, or into an editor.

| You want | Use | Section |
| --- | --- | --- |
| Captions drawn into the video file | `.ass` (keeps highlight, pop and style) | [Burn in with ffmpeg](#burn-in-with-ffmpeg) |
| Captions you can edit in an editor | `.srt` | [Importing SRT into an editor](#importing-srt-into-an-editor) |
| Styled captions in Blender | burned video, or `.srt` | [Blender's VSE](#blenders-video-sequencer-vse) |

Only ASS keeps the word highlight, the pop, the box, the emphasis colour and the font.
SRT and WebVTT carry the words and timings only, so an editor styles them itself.

## Burn in with ffmpeg

```bash
caption-forge convert words.json -o captions.ass
ffmpeg -i video.mp4 -vf "ass=captions.ass" -c:a copy out.mp4
```

ffmpeg must be built with libass (`ffmpeg -filters | grep ass` lists the `ass` filter).
Most packaged builds have it.

### Match the video size

The ASS file declares a canvas (`PlayResX` and `PlayResY`): 1080x1920 for `shorts` and
`reels-lower`, 1920x1080 for `youtube`. libass scales the captions to the video, so a
different video size still works, but the font size and margins scale with it. Pick the
preset that matches your video's shape. For a different size, set a custom preset's
`width` and `height` (see [Custom presets](../README.md#custom-presets)).

### Fonts

The `font` in the ASS file is looked up by name among the fonts installed on the machine
that runs ffmpeg. If it is missing, libass substitutes another font and the look changes.
To use a font that is not installed, put its `.ttf` or `.otf` files in a folder and pass it
as `fontsdir`:

```bash
caption-forge convert words.json --font "Montserrat ExtraBold" -o captions.ass
ffmpeg -i video.mp4 -vf "ass=captions.ass:fontsdir=fonts" -c:a copy out.mp4
```

`--font` takes the font's family name as the system lists it, not the file name.

### Paths with spaces or colons

Inside `-vf`, `:` separates filter options, `,` separates filters and `\` and `'` are
escape characters, so paths that contain them break the filter. The simplest fix is to run
ffmpeg from the folder that holds the captions and use short relative names. If you must
use an odd path, quote it inside the filter:

```bash
ffmpeg -i video.mp4 -vf "ass='my captions.ass'" -c:a copy out.mp4
```

On Windows, write drive paths as `C\:/captions/captions.ass`, or use a relative path.

### SRT or VTT, and re-encoding

The `subtitles` filter burns SRT and WebVTT with a plain style, which you can set with
`force_style` (ASS style fields):

```bash
ffmpeg -i video.mp4 -vf "subtitles=captions.srt:force_style='FontName=Arial,FontSize=18,Alignment=2'" -c:a copy out.mp4
```

Burning in re-encodes the video, so pick the quality yourself, for example
`-c:v libx264 -crf 18 -preset slow -pix_fmt yuv420p` (yuv420p plays everywhere). The audio is
copied untouched with `-c:a copy`.

### Soft subtitles instead

To keep the captions switchable rather than drawn in, put them in an MP4 as a text track:

```bash
ffmpeg -i video.mp4 -i captions.srt -c copy -c:s mov_text out.mp4
```

Players show them as a subtitle track, but most social platforms ignore these tracks.
Upload a burned-in file there.

## Importing SRT into an editor

```bash
caption-forge convert words.json -o captions.srt
```

Use SRT for editors. It is the one subtitle format all of them read, and each cue is a
short group of words, so there is no need to retime anything. Menu names change between
versions, so treat the paths below as a guide.

### CapCut

1. Open your project and go to **Captions**.
2. Choose the import option for a subtitle file (the local captions or "Import caption"
   entry) and pick `captions.srt`.
3. The cues arrive as text clips on the timeline, which you can restyle in bulk.

CapCut applies its own style to imported cues, so the preset's font, colours and word
highlight are not carried over. If you want those, burn in the `.ass` with ffmpeg and
import the video.

### Adobe Premiere Pro

1. Choose **File > Import** and select `captions.srt`. It appears in the Project panel as
   a captions item.
2. Drag it onto the sequence above the video. Premiere places it on a captions track.
3. In the Captions workspace, or the Essential Graphics panel, set the font, size, colour
   and position. Use **Graphics > Upgrade Captions to Graphics** if you want to animate
   the cues as ordinary text layers.

### DaVinci Resolve

1. Open the **Edit** page, then choose **File > Import > Subtitle** and select
   `captions.srt`.
2. The cues go into the media pool. Drag the item onto a new subtitle track above the
   video.
3. Select the track in the Inspector to set the font, size, colour and position for the
   whole track.

### Check the timing

If the captions start late or early, the video was probably trimmed after the captions were
made. Shift all times with `--offset`, in seconds, and convert again:

```bash
caption-forge convert words.json --offset -1.5 -o captions.srt
```

## Blender's video sequencer (VSE)

Blender's sequencer has text strips and can import subtitle files in recent versions, but
it does not draw `.ass` styling (the highlight and pop will not appear). Two ways in:

- **Burn first (best look).** Make the video with ffmpeg as above, then add the finished
  video as a movie strip. The captions are part of the picture, so nothing depends on
  Blender's text support. Use this when you want the styled word highlight.
- **Import SRT.** If your Blender version offers a subtitle import in the sequencer's
  **Strip** or **Add** menu, import `captions.srt`. You get one text strip per cue, which you can
  restyle, move and animate like any text strip. Older versions have no import, so
  you would add text strips by hand.

For word-level control, `caption-forge convert words.json -o captions.json` gives the cues
and each word's start and end in seconds. A short Python script can turn those into text
strips with the word timings you need.
