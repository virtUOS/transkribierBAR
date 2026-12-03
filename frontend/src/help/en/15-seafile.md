# Save to {{seafile_name}}

## What this is for

transkribierBAR can save your transcriptions in one of your libraries in {{seafile_name}}. You connect the library once. From then on, every transcription that finishes is copied there automatically unless you turn that off, and **Save to {{seafile_name}}** on a transcription's page saves its current state.

transkribierBAR deletes nothing in {{seafile_name}}. When a transcription is deleted here, with **Delete transcription** or after its period (see "Archive"), its copy in {{seafile_name}} stays.

## Where the files go

Each transcription gets a folder of its own inside the folder you choose in the settings, `/transkribierBAR` unless you change it. The folder is named after the date the transcription was created and its title, for example `/transkribierBAR/2026-12-03 Team meeting`. The date is the one in UTC, so shortly after midnight it can be the previous day's date. Without a title, the file name without its extension is used. Characters such as `/` or `:` become `_`, and very long names are shortened. Missing folders are created. If another of your transcriptions was already saved into a folder of that name, the new folder gets a number, for example `/transkribierBAR/2026-12-03 Team meeting (2)`. A folder of that name that no transcription here uses, for example one from before you disconnected, is used as it is.

The folder is fixed at the first save. Later saves of the same transcription go into the same folder, even after you rename the transcription.

## Connecting a library

First create an API token for the library in {{seafile_name}}:

1. In {{seafile_name}}, point at the library you want to save into and open its menu with the small arrow next to it. Choose **Advanced**, then **API Token**.
2. Under **App Name**, enter a name, for example transkribierBAR. Under **Permission**, choose **Read-Write**, then click **Submit**.
3. Copy the token that appears in the **API Token** column.

Then click **Settings** in the header of transkribierBAR. In the **Save to {{seafile_name}}** section, paste the token into **Library API token**. The other fields come preset:

- **Folder** is the folder in the library that holds the folders of your transcriptions. Preset: `/transkribierBAR`.
- **Formats** are the formats of the transcript, from TXT, SRT, VTT and JSON. Preset: TXT and SRT. At least one stays selected.
- **Include the recording** also saves the audio or video file the transcription was made from. Preset: on.
- **Save automatically when a transcription finishes** turns on the automatic copy. Preset: on.

Click **Connect**. transkribierBAR checks the token with {{seafile_name}} and creates the folder if it does not exist yet. Once connected, the section shows the name of the library and a link that opens the folder in {{seafile_name}}. The token is not shown again; transkribierBAR stores it encrypted.

Your account connects one library. **Save changes** saves changes to the folder, the formats and the options. After you change **Folder**, each transcription gets its folder in the new place at its next save; copies saved before stay where they are. To use a different library, click **Disconnect** and connect again with a token of that library.

## The automatic copy

If **Save automatically when a transcription finishes** is on, every transcription of yours that finishes from then on is copied. When this service offers AI features, the copy starts after the title has been generated, because the title names the folder. The copy contains:

- the transcript in each chosen format, named after the file, for example `interview.txt` and `interview.srt`;
- the recording under its file name, if **Include the recording** is on.

The copy runs in the background. Whether it succeeds or fails, the transcription itself stays as it is. Transcriptions that finished before you connected are not copied automatically. Changes made later, such as edits, speaker names, a refinement, a translation or analyses, are not copied automatically either. For both, use the button described next.

## Saving the current state

On the page of a finished transcription, **Save to {{seafile_name}}** is next to **Delete transcription**. It saves the transcription as it is now:

- the transcript with your saved edits and speaker names, in each chosen format, for example `interview.txt`;
- the refinement, if there is one, for example `interview.refined.txt`;
- the translation, if there is one, with its language code in the name, for example `interview.en.txt`;
- every analysis as a Markdown file, for example `interview_analysis_summary.md`;
- the recording, if **Include the recording** is on and the folder does not yet contain a file with its name.

Files with the same name are overwritten. {{seafile_name}} keeps their older versions in the file history, as far as the library's history setting allows. Files that an earlier save wrote and this one does not stay in the folder.

While the editor has unsaved changes, the button is disabled; pointing at it shows **Save your edits first.** Save them with **Save changes** first. While a save is running, the button is disabled too.

If no library is connected, or its token no longer works, the page shows **Connect {{seafile_name}}** instead, which opens the settings.

## Status and errors

Next to the button, a line shows the last save of this transcription, the automatic copy included: **Saving to {{seafile_name}}…** while it runs, then **Saved to {{seafile_name}}** with the date and time and the link **Open folder**, or a message in red if the save failed. The error messages also appear in the settings when connecting fails.

| Message | Meaning and what to do |
| --- | --- |
| **The library API token is invalid or was revoked. Create a new one in {{seafile_name}}.** | {{seafile_name}} did not accept the token. Create a new token as described in "Connecting a library" and paste it in **Settings** into **Library API token**, which is shown again. Then click **Save changes**, or **Connect** if you were connecting. |
| **The library API token can only read. It needs read-write permission.** | Create a token with read-write permission. If the library is connected already, click **Disconnect** in **Settings** first. Then connect with the new token. |
| **The library or folder was not found.** | Check in {{seafile_name}} that the library still exists. |
| **The library is over its quota.** | The library is full. Make room in it, then save again. |
| **There is too much to save at once.** | **Save to {{seafile_name}}** sends at most 50 files and 20 MB of text at once, or {{seafile_name}} refused a file as too large. Choose fewer formats, or turn off **Include the recording** if the recording is too large. |
| **{{seafile_name}} could not be reached.** | Try again later. |
| **The save was interrupted. Try again.** | transkribierBAR was restarted during the save, or could not record how the save ended. Click **Save to {{seafile_name}}** again. |
| **The folder name is not valid.** | A **Folder** must not contain a backslash, control characters or emoji, and none of its parts may be `.` or `..`. Correct it. |
| **No library is connected.** | Connect a library in **Settings**. |
| **Saving to {{seafile_name}} failed.** | Any other error. Try again later. |

## Disconnecting

In **Settings**, **Disconnect** asks **Disconnect from {{seafile_name}}? Files already saved there stay.** After you confirm, transkribierBAR deletes the stored token and forgets which folders it saved into. No new copies are made.

The token still exists in {{seafile_name}}. Delete it there too, in the library's menu under **Advanced** and **API Token**.
