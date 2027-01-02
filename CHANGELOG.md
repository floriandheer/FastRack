# Changelog

All notable changes to FastRack will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.43.1] - 2027-01-02

### Fixed
- **A tool in a window of its own stays open.** The window could disappear by itself, for example when you opened Settings, and then the tool didn't
  open from the sidebar either. This was so for every tool with *Pop out*.

## [0.43.0] - 2027-01-02

### Added
- **Global Cleanup shows the folders you dropped at the top**, each as a rounded label with its name. The line at the bottom has the full path while the mouse is on
  one, and its cross takes that folder out of the cleanup. The folder itself stays.

## [0.42.0] - 2027-01-02

### Changed
- **Global Cleanup has no fold-out settings anymore**: folders come in by dropping them on the page. The other kinds of files to look for, and how old
  temporary files have to be, are always in sight on their own tabs. Temporary files are always those of this computer.

## [0.41.0] - 2027-01-02

### Changed
- **Display Profiles is a page in FastRack** instead of a window of its own, with the look of the other tools. Your monitors are side by side at
  the top, with the profile each one uses and how old it is; Left and Right go from one to the other. Under them are the profiles of the
  chosen one. The green button is *Save this calibration* when Spyder made a new one, and *Use this profile* when you choose an older one.
- *Identify* and *Open Spyder* are beside the green button. Loading the curves again, removing old profiles, the folder and the color settings of
  Windows are under *More* (Shift+Enter). A monitor's name, and picking another profile file, are in the settings of the page.

## [0.40.0] - 2027-01-02

### Added
- **Drop folders on Global Cleanup.** Drag one or more folders from Explorer or Finder onto its page and it lists at once what can go from
  all of them. With more than one, each line starts with the folder it is in. The next drop takes the place of the one before.
  Nothing is deleted until you press the button, and the folders you drop stay themselves. On *Temporary files* a drop goes to
  *Empty folders* instead, so files aren't deleted only because they are old.

## [0.39.0] - 2027-01-02

### Added
- **The Data icon opens a dashboard**: what needs a look, each page in short, the last copies, whether the NAS and Syncthing are on, and how much
  room is left on your drives (yellow with less than a tenth free). Click what needs a look, and the panel has the button for it.
- **Collections says when everything was last copied**, instead of a tick that only meant you had written down a backup. Green is fine, yellow
  is late. Late is after 7 days; *Edit > Late after* changes that for each row. FastRack remembers the date of Sync to Cloud, Sync to PowerAmp,
  the Traktor drive and Software Config Sync from this version on, so those say *Not known yet* until their next run. It reads Resolume Sync,
  Syncthing, and the backups of your websites and of FastRack itself where they are. The last two have a row of their own now.
- **Back up what is due**: one button for all late rows that a click can back up. It first shows what it will do and what can't go now
  (Resolume still open, the NAS off), and starts only after your click.
- **A Software page** beside Hardware, with each program's folder and whether its settings here are newer than their copy on the NAS.
  Software Config Sync and the launcher are buttons on that page.
- **Notes typed straight in the panel** of every row, as with projects: they save by themselves, and links work. **N** goes there.

### Changed
- The list of your own data is a page of its own, *Collections*, beside Software and Hardware. The table with all places, and the lists of groups, locations and transports, are on the page *Set up*, last of the pages.
- A program with a folder on the NAS no longer warns that it has no backup.

## [0.37.0] - 2027-01-01

### Added
- **Links in notes are clickable.** A web address (`https://...` or `www....`) or a mail address in the notes box is blue and underlined, and
  a click opens it in your browser or mail program. `[the name](https://...)` shows only the name. While the mouse is on a link, the line
  at the bottom says where it goes. It works in the notes of projects and of sandbox files. To change a link, click beside it and
  use the arrow keys.
- **So are folders**: `P:\Work`, `\\NAS\music`, `~/Music`, `/Users/...` and `/Volumes/...` open in Explorer or Finder. A file is shown in
  its folder. With a space in the last name only its first word is underlined, but the click finds the whole folder. Put it between `"` and
  all of it is.

### Fixed
- Bold, italic and strikethrough leave an address in a note whole: underscores in it no longer disappear, and the buttons mark all of it.

## [0.36.0] - 2027-01-01

### Added
- **Open your NAS with one click.** The list of the Data Manager has a part *NAS* with two buttons: *Open folder* shows all its shared
  folders in Explorer or Finder, and *Open web interface* opens its sign-in page in the browser. Both are in Ctrl+K too: type `nas`.
  When the NAS is off or you are on another network, FastRack says so after a few seconds and keeps working meanwhile.
- **Its addresses are in Settings > Paths**, for each computer: a name or an IP address, and if you like another address for the web
  interface, QuickConnect for example. They stay on your computer, and FastRack keeps no password of the NAS.

## [0.35.0] - 2027-01-01

### Added
- **From Traktor Music Sync or Traktor Playlist Sync straight on to the drive.** After an export that went well, the green button on their
  page is *Sync to drive*. It starts the export of Traktor Drive Sync at once, with the settings of the last time, and the bar at the
  bottom shows how far it is. Its page opens only when the songs may not fit or most of the drive would be deleted. Exporting once more
  is the smaller button beside it, and choosing other playlists or settings makes it the green one again. Traktor Drive Sync by itself
  still only does the drive.
- **The same button in the bar at the bottom**, for one click on the name of one of these two, and in the panel of the job (J). It stays there
  until you use it, click it away or start Traktor Drive Sync.

## [0.34.1] - 2027-01-01

### Changed
- **The list beside the icons keeps the title *Tools* on every category**, instead of repeating the category's name. In Business and the
  Data Manager it is *Pages*.
- **No *Dashboard* row in the lists of Business and the Data Manager.** Their first page is now called *Business* and *Data*, and choosing one
  of them shows it, also by keyboard. With another page open, a click on its icon goes back to the first page; the next click folds the list.

## [0.34.0] - 2026-12-31

### Added
- **Save the ticked playlists as a preset on the pages of Traktor Music Sync and Traktor Playlist Sync**, with *Save as preset…* beside
  the green button, as Sync to PowerAmp has.
- **Update a preset with one click.** Choose a preset and tick other playlists, and an *Update* button with its name shows. On all three pages.

## [0.33.0] - 2026-12-30

### Added
- **Delete the photos you rejected in Darktable with one click.** When a photo project has photos with a red cross, its panel has a red
  button: *Delete 33 rejected photos*. The RAW file, the JPG, a TIFF and the Darktable files (`.xmp`) with the same name go to the
  Recycle Bin together, also when only one of them is rejected. `_export` and other folders that start with `_` are left alone.
- **Delete rejected photos** under *More* and in Ctrl+K shows them first, to leave some out. A photo is not chosen there, and left
  alone by the red button, when its other file has two stars or more or when you kept a duplicate of it in Darktable.

- **Open in Darktable clears the photos you deleted.** A rejected photo whose file is gone from the folder leaves Darktable's list. Other
  missing photos stay, and no file is touched.

## [0.32.0] - 2026-12-30

### Added
- **The Data Manager has a Hardware page.** Every device in `P:\Hardware` is a row with a button for what is in its folder: Folder,
  Mapping, Manual, Settings backup, Licence and Driver. A click opens the file; of a driver it shows the file in its folder, so that
  nothing is installed by accident. Several of a kind (*Drivers · 7*) open the folder. What is in `_OLD` is left out.
- A new folder shows by itself, with **Add** to put it in the list (or **Add all**), without a form. Its notes, programs and
  preferences folder are kept there. A folder with only folders in it, such as `Denon`, is a brand with a device in each.
- **Ctrl+K finds your devices and their files**: "denon" opens its folder, "mapping" the MIDI mapping.
- A device can work with a program: with *App* on Traktor, the Denon has a button in Traktor's panel. *Add* fills it in for a Traktor mapping.

### Changed
- A device's buttons say *Folder* and *Preferences*, no longer *Pipeline* and *AppData*.
- A device whose folder got a longer name (`Wacom`, now `Wacom Intuos Pro M`) finds it again by itself.

## [0.31.0] - 2026-12-30

### Added
- **The list beside the strip shows what you are at, without Enter.** Up and Down through the tools of a category, the pages of Business
  or the Data Manager open each one in the large view right away. Nothing runs by that: Enter runs a tool that runs with one click, and
  goes into the others, as D does. Left goes back to the strip, and the page of the place is there again: the Dashboard, in Business and the Data Manager.
  Nothing in the list is marked then.
- What has no page in FastRack (Contacts, Homebox, Quick Write…) says what it is and what Enter does. So does a group such as Channels.

### Changed
- **The title and the buttons beside it (Folder, Notes, Settings) are in the same place on every category, the Sandbox, Business and the
  Data Manager.** They all switch to icons only at the same moment too. The button back to your project comes after them, so it moves nothing.

## [0.30.0] - 2026-12-30

### Added
- **Your project comes along to the Sandbox and Business, with the keyboard as with the mouse.** The arrows on the strip show the
  categories they pass, but your project stays the one you came with until you go into another category (D, Right, a click, its
  letter) or do something with a project there. The bar at the bottom says so: *Still with …*.
- **Shift+S** opens the Sandbox of your project's category, **Shift+C** opens Compose with its client and name filled in.
- **Backspace** goes from the Sandbox, Business and the Data Manager back to your project. The Sandbox has its name beside the title;
  a click on it does the same.

### Changed
- From the Overview, Business or the Data Manager the Sandbox opens on the category of your project too, not on the general one. A second
  press on Sandbox still gives the general one.

## [0.29.1] - 2026-12-30

### Changed
- **The two panels that fold are islands of the same kind:** the list at the left and the panel at the right have the same colour, round
  corners and a bit of room around them, with their arrow on the island itself. The light line beside the list is gone. A folded one is
  only the narrow bar with its arrow.

### Fixed
- In a window under about 1300 wide, the Data Manager pushed the panel on the right, with its arrow, out of the window. Its page now
  gets narrower: some buttons go first, then the columns with the places, which are in the panel too.

## [0.29.0] - 2026-12-30

### Changed
- **The left panel is a strip with every place, and beside it only what belongs to the place you are in.** The Overview, the Sandbox, the
  six categories, Business and the Data Manager are icons with their name in one column. The list beside it has the tools of a category, or
  the pages of Business and the Data Manager. It is there on every place, also where there are no tools, so nothing moves when you go to another.
- **Q folds only that list; the strip always stays.** It stays folded when you go to another place and after a restart. With the mouse:
  a click on the narrow strip between the two, with an arrow that moves along with the place you are in, or on that place itself.
- **The panel on the right folds with a click too:** on a narrow strip with an arrow at the right edge of the window, level with
  *Selected project*. The arrow stays in the same place, open or folded. E still does the same.
- **Folding a side panel is smooth.** The page gets its new width in one step and the cards glide to their new places. The photo covers
  stay, where they were loaded anew and flickered. The first card in view, or the selected one, stays in view.
- Up and Down move over the strip, Right or S goes into the list, Left, W or Esc back to the strip. The blue bar stays at the far left for both;
  in the list the row you are at has a blue edge.
- The lists of Business and the Data Manager no longer stay open beside your projects. Business starts with its Dashboard, and *Compose*
  still starts with the selected project.
- In a low window the strip shows only the icons. The bar at the bottom says the name of the one under the mouse.

### Removed
- *Tile* or *Banner* in Settings > Sidebar: on the strip every place is as wide.

## [0.28.3] - 2026-12-30

### Fixed
- **A published website no longer keeps saying that it isn't online yet when you published another one at the same time.** The one that
  finished last wrote back what it had read at its start, and so undid what the other had noted. Saving the website settings during or
  after a publish could do the same. Each publish now notes only its own site. If that can't be saved, its output says so.

## [0.28.2] - 2026-12-30

### Changed
- ***Open export* in a photo project opens XnView MP** instead of IrfanView, on Windows and on a Mac, where the button now is too. *Edit in
  Affinity* is under *More* on both. XnView MP is in the list of Workstation Apps.

## [0.28.1] - 2026-12-29

### Changed
- **The button beside *Open in Darktable* in a photo project's panel is now *Open export***, instead of *Edit in Affinity*, which stays
  under *More*. It opens the first picture of the project's `_export` folder in IrfanView. On a Mac, where there is no IrfanView, the button is still *Edit in Affinity*.

## [0.28.0] - 2026-12-29

### Added
- **Notes for each project, at the bottom of its panel.** Type there and it saves by itself, as `Project_Notes.txt` in the project's
  own folder (in `_LIBRARY` when it has one), so the note moves along to the archive and any program can open it. **N** goes to the
  box, Esc or a click next to it leaves it. Notes you gave with *New project* show there too.
- **Fat, cursive, struck out, headings, lists and boxes to tick**, with buttons above the box, or Ctrl+B, Ctrl+I and Ctrl+Shift+X. The
  file keeps them as Markdown (`**fat**`); FastRack shows the signs only on the line you are in, as Obsidian does.
- The note of a file in the Sandbox has the same box, in the same place.
- When a note was changed on the other computer in the meantime, that version is kept beside it.

### Changed
- *Add to notes…*, which wrote a line in the notes of the category, is gone: *Write a note* goes to the project's own. The notes of a
  category open with **.** or the button beside its title. The files are as they were.
- Your notes are never published with a site, and don't make Publish build it again.

## [0.27.0] - 2026-12-28

### Added
- **Quick projects in the Sandbox**, for small and temporary things. Give one a name (Ctrl+N in the Sandbox, or *New quick project* in
  Ctrl+K) and press Enter: that makes a folder with today's date in `_Sandbox`. It has no client, category or steps. Files dropped
  on the page are copied into a new one, and a folder keeps its own name; the originals stay where they are.
  The plus in front of the name does the same with a folder you choose in a window.
- The green button of a quick project opens the work file you saved last. *Make it a project...* opens the form of a real project, and moves
  its files into that project's folder, in `From_Sandbox`. *Throw away...* asks first, and moves the folder to the Recycle Bin.
- **Every category has its own sandbox on the Sandbox page.** From a category, *Sandbox* opens the sandbox of that category, on the
  project you had selected if that is in it. From the Overview, or with a second press on *Sandbox*, it opens the general one. The strip at the
  top goes to the others. Projects made with the *Sandbox* box are listed there too, with *Show project* and *Promote...*.
- *Move to...* takes a quick project from the general sandbox to that of a category, or back. *Make it a project...* doesn't ask for the
  category when its sandbox says so.
- One that wasn't touched for a month says so in the list. Nothing is thrown away by itself.

### Changed
- **Overview and Sandbox are one switch**, with the look of *Business* and *Data Manager* at the bottom.
- The Sandbox lists the quick projects first, the one you worked on last at the top. Other files and folders are below them, as before.
- A folder in the sandbox of a category with only a date and a name is a quick project, and no longer becomes a project by itself in Audio and Photo.
- The Sandbox reads its folder again when you come back to FastRack from another program.

## [0.26.0] - 2026-12-28

### Changed
- **A new photo project imports its card in the bar at the bottom.** *Create* closes the form at once and the project is there, while
  the import goes on in the bar: how far it is, *Stop*, and how it ended. You can work on something else in the meantime. Before, the
  form stayed open until every picture was copied. Closing FastRack while it runs asks first.

## [0.24.0] - 2026-12-26

### Changed
- **Business and the Data Manager have the same kind of list.** The title is the name of the button: *Business* or *Data Manager*,
  which was *Tools*. The first row is *Dashboard* in both: the *Data map* has that name now, also above its page.
- **The tools of Business are in its own list**, and no longer under the categories. *Contacts* comes after *Companies*. *Channels*
  (Webshop, Portfolio, HYPHEN-V, Social post) and *Inventory* (Homebox, InvenTree) are one row each: a click folds them open or
  closed, and that is remembered. They can be reached from every page now, not only with Business open.
- The rows of these lists are a bit lower, and every row of Business says in the bottom bar what it is for.

## [0.23.3] - 2026-12-26

### Changed
- The button for the grid and the list is a square.

## [0.23.2] - 2026-12-26

### Changed
- **The list has one size everywhere again**, also in Photo, where it looks like any other. Only the grid of photo covers keeps a
  size of its own.

## [0.23.1] - 2026-12-26

### Changed
- **The button for the grid and the list is an icon**, in the project browser and in the Sandbox. It shows the view that a press
  gives, and changes with it. Its name shows in the bottom bar under the mouse.

## [0.23.0] - 2026-12-25

### Changed
- **Photo has its own size slider.** With only *Photo* open, the slider above the projects sets the size of the photo covers, and of
  the lines in the list, without changing the other categories. Both sizes are remembered, and start as they were.

## [0.22.2] - 2026-12-25

### Changed
- **A faster sync to the phone.** The next songs are converted while the ones before them are copied, up to four at a time. What is
  on the phone is looked at once instead of twice, which took seconds each time.

## [0.22.1] - 2026-12-25

### Fixed
- **Every sync to the phone copied all album covers again**, since 0.21.1, which took minutes. A new Android counts sizes in another
  way, so all covers seemed too large. Only the ones that are too large or missing are copied now.

## [0.22.0] - 2026-12-25

### Added
- **Save as preset** on the page of *Sync to PowerAmp*: keeps the playlists that are ticked under a name. The preset is chosen right
  away, and it's in the list at *Playlists*. Before, this was only in the tool's own window.

### Fixed
- **Songs that went missing on the phone when only the capitals of their folder differ.** With *Charli XCX* in the library and
  *Charli xcx* on the phone, *Sync to PowerAmp* copied the song again and then deleted it as one that is in no playlist: on the phone
  those are one folder. The same for a sync to a folder. Such a song now counts as there.
- The log of a sync names the covers it adds to the phone. It was silent meanwhile, and seemed to have stopped.

## [0.21.2] - 2026-12-25

### Fixed
- **Songs with an apostrophe stayed on the phone.** *Sync to PowerAmp* couldn't delete a file with a `'` in its name or folder, such
  as *It's True*. The next sync removes the ones that are in none of your playlists, and still asks first when that is a lot.

## [0.21.1] - 2026-12-25

### Fixed
- **Album covers missing in PowerAmp.** *Sync to PowerAmp* copied covers at their full size, and PowerAmp skips the ones over about
  4 MB. Covers are now made at most 1000 pixels wide or high. The next sync replaces the ones on the phone that are too large.
- The clean-up at the end of a sync could delete the cover of an album that is still in your playlists, such as after renaming its songs.
- With more images in an album's folder, one named *cover*, *folder* or *front* is used, then the picture in the song. It was whichever
  image came first. An image that can't be read no longer leaves the album without a cover.
- The log of a sync names the folders it found no cover for.

## [0.21.0] - 2026-12-25

### Added
- **Remove a project whose folder you deleted.** *Folder Not Found* now has *Remove from FastRack*, for every kind of project. It is the
  only way to remove one: delete the folder outside FastRack first. When the drive is off, FastRack says so and doesn't offer it.
- *Rename*, *Archive* and *Restore* say that the folder is gone before they ask anything else.

## [0.20.2] - 2026-12-25

### Changed
- *Business* and *Data Manager* open the Dashboard and the Data map right away, with their list. Pressing the chosen one again still only
  folds the list away. The selected project stays, and Compose starts with it.

### Fixed
- **Test mode counted 0 test PDFs** when you had made one, and Compose showed the old next number until you left it. What is open
  now follows at once when test mode goes on or off. Only what was shown was wrong: a number is always taken from the books.
- **The folder _DEBUG stayed after test mode**, because Finder had put a hidden file in it. Files of a test that wasn't counted are
  deleted too. If some of an earlier test are left, Settings > Business says so and can move them to the Recycle Bin or Trash.
- An invoice window that was opened from a project before test mode went on didn't know of it: it would have put its test PDF with
  the real invoices.
- Test mode can't go on or off while an invoice is being made. An invoice you worked on in test mode asks before it becomes a
  real one, and the button in Compose says *Generate test PDF* while it is on.
- A saved draft of a project's invoice stays when you make that invoice in test mode.

## [0.20.1] - 2026-12-25

### Added
- Press *Business* or *Data Manager* again to fold its list away. Then neither is chosen and the categories and their tools have the
  room, without scrolling on a small screen. The page you are on stays, and FastRack remembers it. **Esc** in the list does the
  same. Opening a page of Business or the Data Manager (**Shift+B**, **Shift+D**) shows its list again.

## [0.20.0] - 2026-12-25

### Added
- **Business and the Data Manager are at the bottom of the sidebar, on every page.** They are one switch: the one you choose has its
  list above it, Dashboard to Companies or the Data Manager's tools. The switch only changes that list, so the page and
  the selected project stay as they are until you click a row. FastRack remembers which one you chose.
- *Data map*, the first row of the Data Manager's list, opens its page. **Shift+B** and **Shift+D** still open Business and the
  Data Manager at once.

### Changed
- The other list of tools says whose they are, such as *Audio tools*. Those of Business (Contacts, Channels, Inventory) show there while
  Business is open.
- In a low window the categories scroll and Business stays in view. **Down** from the last category goes on into the lists; there
  **Left** and **Right** choose Business or the Data Manager.

## [0.19.1] - 2026-12-25

### Added
- **Start over** in Compose empties the invoice you are making. It asks first when there is something of yours in it, and no invoice
  number is used up. (It was called *Reset*, and didn't ask.)
- When you select another project while an invoice is under way, that stays as it is, and a line above it offers to start one for
  the selected project.

### Fixed
- **Compose filled in the selected project only once.** After you took out the customer's name, its VAT number, address and line
  stayed behind, and FastRack took those for work of yours. Now it knows what it filled in itself, and replaces only that.
- Another customer no longer keeps the VAT number, e-mail and address that FastRack filled in for the one before.
- A contact you add while Compose is open is known when you come back.

## [0.19.0] - 2026-12-25

### Added
- **A new invoice starts with the project you selected**: Compose fills in its client, with the VAT number and address from
  Contacts, and its name as the first line, without a price. Everything can be changed, and what you typed is never replaced.
  Personal projects and webshop orders fill in nothing.
- Compose asks before it makes an invoice with a line that has no price.

### Fixed
- **Test mode could change the live webshop.** While it is on, new orders now wait, and FastRack refuses to make an order, to change
  the status or invoice number of one, and to get a PDF (the shop gives an order its number then). Before, a new order could get
  another number because of a test invoice, and FastRack forgot it afterwards.
- Switching test mode off says which webshop invoices and contacts from meanwhile would be lost.
- Deleting an older invoice in test mode keeps its PDF, because switching it off brings the invoice back.

## [0.18.0] - 2026-12-25

### Added
- **E-invoices for Peppol**: select an invoice in Outgoing and press *Make e-invoice*. The file goes beside the PDF, with the same
  name, number and amounts, and has the PDF in it. FastRack doesn't send it: you give it to the service you send with. It is for
  invoices made here to a Belgian business, and says why when it can't make one.
- **Mark as sent**: a note for yourself, with the date, in the panel and in the list. *Not sent after all* takes it away. An
  invoice that is marked can't be deleted, only voided. The marks are in a new table of the invoice database; the invoices and
  their numbers stay as they are.

## [0.17.0] - 2026-12-25

### Changed
- **Business is part of FastRack**: Dashboard, Compose, Outgoing and the others are in the sidebar, under the tiles. It has no
  title bar and status bar of its own any more; year and company are beside the title. What is in the screens stayed.
- **The settings of Business are on the Settings page**: the webshop, the folders of each quarter, test mode (it was called
  debug mode), LibreOffice and the companies file. They stay in the same files, and invoices and their numbers are stored as before.
- In the last quarter you can also make the folders for the first one of next year.

### Added
- **The panel on the right for invoices**: select one in Outgoing for its amounts, what it was for and where its PDF is, with one
  green button for what it needs: *Open PDF*, or *Get the PDF* from the webshop for only that invoice. A right-click gives the rest.

## [0.16.0] - 2026-12-25

### Changed
- **Settings is one page in FastRack**, in the look of the tools, and no window any more. Each change is saved at once, and
  **Undo** (Ctrl+Z) takes it back as long as the page is open. It opens over the tool you have open, and Back shows that again.
  Nothing moves: the same files hold the settings. Everything in the old
  window is on the page.
- **Dark or light** is in Settings > General, and in Ctrl+K (type "light"). The button at the top is gone.
- **Search in Settings** (press **/**): "ableton", "archive", "backup". It looks in every section.
- *Software Defaults* is called **Software versions**, *Pipeline* is **Sidebar**, and what a new computer needs has its own
  section, **Setup**.
- **The two rows at the bottom of the Overview**, the tools you used last and below them your websites, start at the same line.
  A code sign and a globe in front say which is which, instead of the words "Run again".

### Added
- **Websites in Settings**: the login and folders of every website, before you publish the first time, with **Test login** and
  the login of another website in one click. Passwords stay in Windows Credential Manager or the Keychain.
- The template of Photo is in Settings too. The gear beside the title of Photo opens it there.

### Fixed
- **A website whose drive was off lost its login** when Publish saved its settings at that moment.

## [0.15.0] - 2026-12-25

### Changed
- **New project looks like the tools**, for every kind of project: one line for each thing you fill in, with the folder it
  goes in among them, and the green button at the bottom right. In a low window the form scrolls.
- **Client suggests your contacts** while you type, those that Contacts shows in this category. Down lists them all, Tab or
  Enter takes one, and Esc keeps what you typed. A new name still works.
- **Personal is next to Client**, because then the client is you. Untick it and the client you typed is back, for a Physical
  project too.

### Fixed
- **The Client field got wider while you typed** in New project, and pushed the other fields away.
- Website URL is a normal text field. It was a list without choices.

## [0.14.0] - 2026-12-25

### Added
- **The other tools have the same page too**: Traktor Music Sync, Traktor Playlist Sync, Traktor Stems, Sync to
  PowerAmp, Import Recording, MusicBee Cleanup, Sync to Cloud, Print Notes, Receipts, Resolume Sync, Add Text to Image
  Metadata, Global Cleanup, Software Config Sync, Software Launcher, Laragon Workspace Manager, Backup Manager,
  WP Backup and the four Channels (Webshop, Portfolio, HYPHEN-V, Social post). Each shows what it will do before you
  start it, and its button says so. What is rarely needed is still in the tool's own window, under **More…**
- **Print Notes and Receipts show the paper** beside the list, with how long it gets.
- **Search in a long list** of a tool: press **/**. F5 looks again.
- **Backup Manager can check a backup** you choose, and **Channels can publish several projects at once**.

### Changed
- **More files go to the Recycle Bin** instead of being deleted for good: Global Cleanup and Resolume Sync.
- **Syncthing, Quick Write and Obsidian** say in the bar at the bottom how it went.
- **Publish, Display Profiles, Format Genres and Format Titles** keep their own window. Their main button is green, at the
  bottom right, and says what it does.
- A WP Backup that is being restored, and a site that Laragon Workspace Manager is moving, are finished before Stop
  works, so you never end up with half a database or half a site.

### Fixed
- **A tool's page filled the memory on a sharp screen** (150% or 200% on Windows, Retina on a Mac), because its icon
  kept growing. Since 0.12.0.
- **Sync to Cloud deleted files in the cloud, also when it was told not to.** Everything that was no longer in the music
  folder went. It only copies now, unless you switch deleting on.
- **Sync to PowerAmp** took the cover away from a folder that still had other songs in it, and didn't say when
  a song could not be removed.

## [0.13.0] - 2026-12-25

### Added
- **Traktor Drive Sync has the new page.** Export and Import are one switch, the same as out and in in the Tools
  list. Before you start, it lists which songs are new, which are a newer version and which get deleted from the
  drive, and says when they may not fit. A drive that you connect shows by itself, and settings save at once.

### Changed
- **Sync to PowerAmp says how many songs it will remove** from the phone before it starts, and asks when that is a
  lot: more than 25 files and over a tenth of what is there. One click on its name can't ask, so it leaves those
  where they are and says so.
- **Traktor Drive Sync stops when the DJ Library is empty** and it was told to delete from the drive what is no
  longer in it. It used to empty the drive.

## [0.12.0] - 2026-12-25

### Added
- **The same page for every tool**, starting with Photo: the tool's name, its settings in one line, a list to
  choose from, and one button at the bottom right that says what it will do ("Import 13 shots") and is Stop
  while it runs. It opens inside FastRack, Ctrl+D gives it a window of its own. The other tools follow.
- **Import from card shows every shot** and lets you leave some out. A JPG and its RAW file are one shot. A card
  that you put in shows by itself.

### Changed
- **RAW Cleanup moves files to the Recycle Bin** instead of deleting them for good, and lets you keep some.
  When none of the RAW files has a JPG it chooses nothing by itself.
- **Open in Darktable, Open export in IrfanView and Edit in Affinity** say what is wrong in the bar at the
  bottom instead of in a message box.

### Fixed
- **Sync to PowerAmp on a Mac** reported every track missing, because it dropped the first / of their paths.
- FastRack did not start with Python 3.9, 3.10 or 3.11, although it says those are enough.

### Removed
- **The old FastRack**, now that the new one runs on Windows and on the Mac: its window, its project browser and
  the button for it in Settings > General. Settings, projects and invoices stay as they are.
- **Start in fullscreen** in Settings, which only did something in the old one. FastRack opens the way you left it.

## [0.11.0] - 2026-12-25

### Added
- **Your own websites have a fixed place at the bottom of the Overview**, always in the same order and whatever
  else is on the board. Each says when it was last published, or that it has changes that aren't online yet.
  Down from the end of the list goes to them, Left and Right go through them.
- **Ongoing websites** - a personal website has no progress steps any more, because it is never finished. The
  panel says what is online instead. A client's website keeps its steps. More switches either one.
- **Sites under a site** - floriandheer.com/wiki sits next to floriandheer.com, from their website addresses or
  with "Put under..." in More. Each keeps its own Dev Server and Publish.

### Changed
- **"Run again" is at the bottom of the Overview**, and leaves out your own websites: those are right above it.

### Fixed
- **Publishing a website could remove other websites from the server** - Publish removes what is online but not
  on this computer, also a site in a folder inside it. It now leaves the folders of your other sites alone and
  says which in its log. It stops before the upload when two sites have the same login and remote path.

## [0.10.0] - 2026-12-25

### Added
- **Continue** - the green button of a Visual, Realtime, Audio or Physical project opens the work file you
  saved last, with its name on the button. For a website it is Dev Server, or Open site while that runs,
  and Dev Server and Publish are side by side below it. Build is under More, because Publish builds the site
  itself when it changed.
- **More** - everything you can do with a project, dataset or sandbox file in one menu: the button in the
  panel, a right-click in the list, or Shift+Enter.
- **R works for datasets and sandbox files too**, and the pop-out has the same green button.

### Changed
- **One panel for what is selected** - projects, datasets and sandbox files have the same one: the green
  button, Open folder and More, the tools you use most, progress, facts. What had a button of its own
  before (Rename, Print, Details document...) is under More. Invoices will follow.
- **R no longer ticks a step.** Click the sign in front of a step to tick it, its name to open its folder
  or tool.
- **Enter or a double-click on the Overview opens the project's folder.** "Show in its category" is under
  More.
- **New project is one page** - it starts with the kind you made last, Ctrl+1 to Ctrl+9 choose another,
  and what you typed stays.
- **Green only means: do it.** New project and + Dataset are grey now, Save and the first answer to a
  question are green.

## [0.9.1] - 2026-12-25

### Fixed
- **Create Shortcut works while Synology Drive is running** - it failed with "Unable to remove the
  file to be replaced" when a program that syncs or scans files had the shortcut open at that moment.

## [0.9.0] - 2026-12-24

### Added
- **Ctrl+K finds and starts anything** - a few letters and Enter: a project, a tool, a tool for one
  project ("dev bakery"), a folder, a tab of Settings, a new project. Shift+Enter or a right-click
  does the other thing: a project's folder, a tool's window. Before you type it shows what you used
  last, so Ctrl+K, Enter does the last job again. The field at the top is the same, for the mouse.
- **Run again** on the Overview - the tools you used last, each with its project. A click does it
  again, a right-click opens the tool's window.
- **R does the next step** of the selected project, as the green button does. When every step is
  done it archives the project, after asking. The bar at the bottom says what R will do.
- **Jobs run in the bar at the bottom** - Dev Server, Build and Publish no longer open a window, and
  the Traktor syncs and other tools that run with one click show how far they are. Stop ends a job
  and what it started. A result is one line ("Published, 3 files uploaded"); an error stays until you
  click it away. A click on a job, or J, shows everything it said, with Run again. A right-click on
  Publish opens its window. It opens by itself when something has to be filled in first.
- **Closing FastRack asks first** when a job is still running. A Dev Server just stops.
- **Sync to PowerAmp is beside the Traktor syncs**, in the Tools of Audio, and still in the Data Manager
  under MusicBee. It runs in the bar too: a click on its name syncs the music and the playlists of
  the last preset to the phone, with the settings of the last sync in its window. The button next to
  it opens the window. The result stays until you click it away when tracks failed, or when the
  clean-up was skipped because it would remove too much.

### Changed
- **Starting FastRack while it is open** brings it to the front, from the taskbar icon, the desktop
  or Startup Apps. A second one no longer opens.
- **The icon on the taskbar and the window are one button** once you pin a new `Fastrack.lnk`:
  Settings > General > Create Shortcut makes it.
- **The bar at the bottom names the keys again** some seconds after a line of the log.

### Fixed
- **Publish finishes a file that was cut off** - after an upload that was stopped or lost its
  connection, the half file stayed online: only its time was compared. The next Publish now compares
  sizes too.
- **Stop during a Publish** also ends WinSCP or the build. They went on in the background.
- **Traktor Music Sync: an import can be cancelled.** Files already copied stay, the XML is not
  changed.
- **Sync to PowerAmp ends when the phone is unplugged** - it went on to convert every other track. A
  sync that is cancelled no longer says that it is complete, and no longer leaves the phone without
  its playlists when that is during the clean-up.

## [0.8.0] - 2026-12-24

### Changed
- **FastRack has new windows, drawn by Qt Quick** - the projects, Overview, Sandbox, Data Manager,
  Business, Settings, the records and every tool have one look and the same keys. The rest is the
  same FastRack, with the same settings, projects and invoices. The pinned icon, the Startup Apps
  entry and `Fastrack.app` start the new windows; nothing has to be set again. The first start
  installs PySide6 (about 100 MB) into the folder `.venv-qml`, once; `install.py` can do that too.
  How everything looks and works: [docs/UI.md](docs/UI.md).
- **The FastRack from before is still there** - Settings > General > Open the old FastRack closes
  this one and opens it (`fastrack_hub_tk.py`). It gets nothing new and will be removed.
- **Projects look the same in every category** - as cards or as a timeline, under a heading per year
  or client. Photo shows a picture of each project on its card.
- **One Selected Project panel, also on the Overview** - only the next step is green. The paths of a
  project are in its full record (Ctrl+I).
- **The filters are one choice each** - a click or a key (1 to 7 and `) picks one, and All is the
  last. Two statuses at once is no longer possible.
- **FastRack opens the way you closed it** - maximised with a title bar, or fullscreen (F11). On
  Windows, a click on it in fullscreen doesn't bring it in front of other windows; Alt+Tab and the
  taskbar do. Settings > General turns that off.

### Added
- **Light mode** - the button at the top. Windows and tools that are open follow it.
- **Business in a window of its own** - Pop out in Business, or Ctrl+D, for the other screen, and
  back. What you are typing moves along.
- **Backspace goes back** to the Overview or Business after Show in its category.
- **On a Mac** (macOS 13 or newer) - one icon in the Dock, called FastRack, and the hints name a
  Mac's keys. Tools that need Windows aren't in the lists. Programs from Homebrew are found, also
  when FastRack starts from the Dock. What rclone asks, and the Dev Server, get a Terminal window. A
  filed invoice gets a link in its project. Publish can build a site there but not upload it: that
  needs WinSCP.

### Fixed
- **Dev Server opens the browser** - it only started the server.
- **Business > Orders shows its orders right away** - the first time you opened it, it stayed empty
  until the next check of the shop.
- **Rename a project to change only its capitals** - FastRack said that the folder already existed.
- **Settings > General scrolls** when it doesn't fit.
- **Traktor Drive Sync keeps the copy that is there** when the new one of a track with accents in its
  name can't be written.
- **On a Mac: names with accents** - as Finder and Syncthing write them they are the same project,
  tag and search result as typed ones, and Traktor Drive Sync no longer removes such tracks from the
  copy. Traktor Music Sync reads the paths of a Mac's library.

## [0.7.0] - 2026-12-22

### Added
- **Traktor Sync: Update Tags** - brings the playlist names (COMMENT) and genre of files already in
  the DJ Library in line with the iTunes XML, for the selected playlists, without copying audio.
  A normal sync leaves existing files as they were exported. Files whose source changed are
  skipped and listed under Sync Progress (the next sync replaces them). Cancel stops it. Needs
  `metaflac` and `ffprobe`.
- **Settings > Workstation Apps: Install** on each missing app that winget can install. It opens
  winget in its own console. Other apps keep only the Download button.

### Fixed
- **Traktor Sync: Start Sync copies files again after Export XML** - it kept exporting only the
  XML until the window was reopened.
- **Traktor Sync: Cancel stops the sync** - it only changed the status text. The sync now stops
  after the current file, keeps what was copied, and leaves the export XML and the other files in
  the DJ Library alone.
- **Traktor Sync: tracks that share a title keep their own file** - the `-01`/`-02` numbers could
  change from one sync to the next, so the XML pointed to another track's file. The names are now
  remembered in `traktor_sync_names.json` in the FastRack profile. Files from earlier syncs are
  recognised by their audio. A file is no longer renamed when a second track gets its title.
  Export XML, Update Tags and Calculate New Tracks use the same names.

## [0.6.0] - 2026-12-22

Everything since January 2025. Builds from that whole period called themselves 0.5.0.

### Added
- **The FastRack profile is backed up once a day** — the invoice registry, project database,
  contacts, activity and settings live on the local disk (`%LOCALAPPDATA%\PipelineManager`),
  outside the synced work folder. FastRack now zips all of it except the logs into
  `<work folder>\_PIPELINE\_Backup\FastRack\<computer>` a minute after start and then hourly
  whenever the newest backup is a day old, keeping the newest 30 per computer. Databases are
  copied with SQLite's backup function (consistent while FastRack writes, including the `-wal`
  file) and integrity-checked. Each zip is read back against its `manifest.json` (sizes and
  SHA-256) before it gets its final name. Settings > General > Profile Backup turns it off, picks
  another folder or keep count, and has Back up now and Open folder. The status log shows each
  new backup, and a failure once. See [docs/PROFILE_BACKUP.md](docs/PROFILE_BACKUP.md), also for
  how to restore.
- **Overview: what you are working on, across every category** — at the top of the sidebar
  (Shift+O), in three columns like the tracker's: **On the board**, every category with how many
  of its projects are on it ("All categories" first; pick one to narrow the list, Left/Right
  with the keyboard), with the **Show** settings under it; the **list** of the projects on it,
  each with its client, category, when it was last worked on and its **next step** ("Ready to
  archive" in blue once every step is done, a stuck step in amber with why, a saved invoice
  draft in green); and a **Selected Project** panel with its progress checklist (click a row to
  tick a step the folder can't show), the next step as the one green button (✓ beside it ticks
  it; **Archive** once every step is done; Open Folder without a workflow) and **Paths &
  documents** (its folder, Open Folder, Project record, Pop out, Show in its category). D steps
  into that panel as in the tracker. A project is on it when you **starred** it
  (★ Star in the Selected Project panel, F in the list or grid; with several selected, F stars
  them all, or unstars them when all are starred), or, with **Starred + automatic** on (the
  default), when it was **worked on lately** (in the last 14 days: its folder opened, an action or
  a workflow step run or ticked, invoiced or created in FastRack, a file written or added in its
  folder, or its own date) or when its **category is cleaned up** (5 or fewer open projects: then
  all of them show). Both numbers can be changed on the board; **Starred** shows only the starred
  ones. Open means active, not a sandbox and not a webshop product (products stay active while
  they are for sale). Archived projects never show; their star is kept for when they are
  restored. Hovering a category, or picking it, says how many of its projects are open and from
  how many all of them show, so it is clear which categories still need tidying. Click a row to
  make it the current project (Business, Ctrl+I, Ctrl+D follow it); double-click or Enter shows
  it selected in its category; G opens its folder; F (or ★ Star in its panel) stars or unstars
  it. The board draws at once and reads the folders on a worker thread (a bounded scan:
  FastRack's own `.fastrack.json`, `node_modules`, `.git` and system clutter don't count),
  again after 10 minutes or with F5. Starred projects have a ★ in the list and on their grid
  card. Stars are saved with the project; what FastRack did to a project is kept in
  `project_activity.json` in the app data folder.
- **Going to a project shows it, whatever the filters were** — from the Overview (double-click or
  Enter) and from Business (← Back to project), when Personal/Work or the Active/Sandbox/Archive
  toggles would hide the project they switch to its own (a personal shoot: Personal; a sandbox:
  Sandbox), and the status line says so. Filters that already show it stay as they were.
- **A project keeps its context across FastRack** — the tracker remembers the project you were on
  per category: coming back to a category, a refresh or a sync selects it again, also after a
  restart. A project you archive (or restore) stays listed and selected until you select another
  one, so you can carry on with it (invoice it, open its folder). The selected project is the
  session's current project: Business shows it in a bar under the top bar with **New invoice for
  this project**, **Project record** and **← Back to project** (which returns to its category
  with it selected; ✕ hides the bar for that project).
- **Project record (Ctrl+I)** — everything about one project in one window, from the tracker's
  side panel, the deck, Business or Ctrl+I: progress with the next step, invoicing (who it bills:
  the project contact, else the company's billing default; the saved draft; the invoices linked to
  it, click one to open its PDF), the WooCommerce order, where it is published (channels) and the
  notes. It reads everything again when you come back to it. Replaces the separate "Client and
  project contacts" button (Contacts… is in the record).
- **Invoice a project from the project** — Invoice (side button or the workflow step) on client
  work opens an invoice for that project in its own window, filled in from its client and contact;
  a project without a real client asks for one first. Generating it links it to the project, puts a
  shortcut in the project (`Outgoing`, else `_LIBRARY`) and closes the window with the project
  still selected. Closing it unsent keeps an **unnumbered draft** per project (never an invoice
  number, so numbering stays gapless), restored the next time and shown in the record; generating
  removes it. Personal projects are never invoiced.
- **The Invoice step reads the invoice registry** — an issued invoice linked to the project ticks
  it ("invoice 012 · 2026-12-20"); a saved draft shows as "draft saved, not numbered yet". The
  folder check (a shortcut or PDF in `_LIBRARY`/`Outgoing`) still counts.
- **Photography projects for a client** — the Photo creation form has a Client field (required
  unless Personal is ticked) and records that client instead of "Photo"; the folder keeps its
  `Date_Location_Activity` name.
- **Import Recording (Audio > DJ)** — moves a set from `Audio/_REC` into a new DJ project
  (`<date>_DJ_<Name>`, made from the DJ folder template, date and name taken from the file name)
  or an existing one, and can publish it to HYPHEN-V in the same step. It is moved, never copied
  (same drive), with its Ableton `.asd` file: web-ready audio (mp3/m4a) goes to the project's
  `_publish` folder, lossless masters to `02_Recordings/<date>`, session folders whole into
  `02_Recordings/<date>`. Nothing is overwritten. DJ projects also get "Import Recording" and
  "Publish to HYPHEN-V" actions and a Progress workflow (Import the recording → Publish to
  HYPHEN-V → Archive); a recording already in the project counts, including what an Ableton
  project in it recorded (`Samples/Recorded`). The HYPHEN-V channel shows how many sets still wait
  in `_REC`, with a button to import them.
- **Business > Channels: publish finished work without copying it** — one window
  (`PipelineScript_Business_Channels.py`) for four channels: Webshop (Physical products'
  `Product_Photo/Publish` → the alles3d site), Portfolio (Visual projects' `_publish` →
  floriandheer), HYPHEN-V (DJ projects' `_publish` → hyphen-v) and Social post (the images Edit in
  Affinity made in a shoot's `_aff`). Publish links the project's publish folder into the site's
  `wp-content/uploads/fastrack/<channel>/<project>` as a folder junction: the files stay in the
  project, nothing is stored twice, and a file changed in the project is what the site serves.
  Take off site removes only the link. A project that moved (archived) shows "Link broken" until
  published again. Each site needs the FastRack Media helper once (Install helper, a must-use
  plugin from `modules/channels_assets`): opening wp-admin then adds the linked files to the Media
  Library; WordPress makes no resized copies of them and never deletes them from disk. Social
  posts are marked posted per image, kept in the project (`_aff/.fastrack_posted.json`). The
  Physical product action "Publish Photos to Webshop" and its Progress step now use the Webshop
  channel instead of `.lnk` shortcuts. Business tools also pass their own `script_args`.
- **FastRack knows where a project is in its process** — the Selected Project panel has a
  Progress checklist of the project's steps, each ticked or not from what its folder shows, and
  the next step is the panel's one primary (green) button; Open Folder and the Actions stay, as
  secondary buttons. Photo: Import from card (pictures in the folder or RAW) → Develop in
  Darktable (.xmp sidecars) → Export to _export (pictures in it) → Archive → Invoice (client work
  only: an invoice or `Factuur` shortcut in `_LIBRARY` or an Outgoing folder). Physical: Model (files in *_Production)
  → Print files to Outgoing → Archive → Invoice; products instead go Pick product photos
  (Product_Photo/Publish) → Publish to webshop and are never archived. Steps the project skipped
  (an archived shoot that was never exported) show as skipped rather than as next; the invoice can
  come at any point. What the folder can't show can be ticked by hand with the ✓ beside the
  button, or by clicking its row (click again to untick); ticks are saved with the project. The
  panel reads the folder again when FastRack comes back to the front, so an export made in
  Darktable meanwhile moves the project on. Workflows are defined per subtype (`workflow` in
  `pipeline_categories.py`), with the folder checks in `modules/project_workflow.py`.
- **Print notes on the receipt printer straight from Obsidian** — new Obsidian plugin in
  `tools/obsidian-receipt-printer` (copy `main.js` + `manifest.json` to
  `<vault>/.obsidian/plugins/fastrack-receipt-printer/`). It adds a ribbon button, the commands
  "Print current note", "Print selection" and "Preview receipt of current note", and "Print on
  receipt printer" to the note, multi-note and editor right-click menus. It calls Print Notes
  headlessly (`PipelineScript_Data_PrintNotes.py --print NOTE [--stdin] [--preview]`), so it uses
  the same printer, paper width, cut and upside-down settings; the editor's text is sent, so
  unsaved edits print too.
- **Environment Setup opens the Synology Drive download page** — once the Folders and/or Drives
  steps (or Run All) have finished without errors, `setup_environment.py` opens
  https://www.synology.com/nl-nl/dsm/feature/drive in the browser, on Windows and macOS, so the
  Synology Drive Client can be installed next. It only opens when the client is not installed yet
  (looked for under Program Files / AppData on Windows and in Applications on a Mac), only once per
  run, and never in a dry run. The confirmation dialogs mention it, and the Synology step's hints
  now point to the same page.
- **Environment Setup shows which steps still need action** — in Settings > General > Environment
  Setup, a line per step sits under the buttons: amber with a dot when the step still has something to
  do (missing folders, a drive mapping that is not active, a scheduled task that is not registered,
  ...) and what is missing, green with a tick when it is done, dim when it does not apply on this
  system (the Windows-only steps on a Mac). The buttons themselves are unchanged. The check only
  looks (it never creates anything), runs in the background, and re-runs when you come back to the
  dialog after starting a step, or with the new Refresh button.
  The checks live in `modules/environment_status.py`; the Folders step now uses the same folder plan.
- **Traktor Stems** (DJ Tools) — everything about Traktor's stems in one window. A status panel
  compares the "has stems" link on each track in `collection.nml` (bit `0x40` of `INFO FLAGS`)
  with the stem files actually on disk, and the tabs follow the life of a stem:
  - **Create stems** (macOS) — pick a playlist; it presses Traktor's Shift+S for each track
    (Down arrow in between) and waits for the "Finalized stem separation process" line in
    Traktor's log instead of a fixed delay. Tracks that already have stems, or got them in a
    recent run, are stepped over, so an interrupted run resumes. It stops if Traktor reports a
    different track than expected (browser not in playlist order), if no result arrives in
    time, or if Traktor loses focus or quits; failed tracks are listed. Keeps the Mac awake.
  - **Re-link** — sets the link again on tracks whose stem file still exists. Traktor's logs say
    which track each stem file was made for, a collection backup says which tracks had the link;
    titles shared by several tracks or no longer in the collection are skipped and listed.
  - **Clean up** — remove the links (only those without a stem file, or all), delete the stem
    files (to the Trash through Finder on a Mac, or permanently), or both at once in the safe
    order (links first). Only `*.stem.mp4` files of the exact shape Traktor writes are ever listed.
  Every change to `collection.nml` makes a timestamped backup first and needs Traktor closed;
  the command line (`status`, `playlists`, `create`, `relink`, `unlink`, `delete`, `clean`)
  only previews unless `--apply` is given.
- **One-click tasks run in their own console window** — on Windows, a hub
  button that runs a task directly (Sync to Traktor, Sync Traktor Playlists)
  now opens a dedicated, titled console window with that task's live
  progress, so tasks no longer share one log. The window closes 10 seconds
  after a successful run (press a key to keep it) and stays open on an error
  until a key is pressed; the hub status line still reports started/finished.
  Both tasks first state whether they are replaying an export or an import
  (the mode last used), since an import changes Traktor's `collection.nml`.
  Change `CONSOLE_CLOSE_AFTER_SECONDS` in `modules/ui_script_runner.py`
  (0 = close immediately, negative = always wait).
- **Sync to Traktor direct run now logs its full progress** — every step line
  that previously only went to the hidden window (copying, conversions,
  kept/moved files, the playlist doctor's findings) is also written to the
  task's log and console. In a direct run the playlist doctor never opens a
  window: it resolves dead entries for that sync only and logs them.
- **MusicBee Cleanup** — new standalone Audio tool (no other tool or service
  needed) to keep MusicBee playlists clean. Scans the playlist files against
  MusicBee's iTunes XML and lists, per playlist: dead entries (replaced with
  the real library track when exactly one matches), the same file listed more
  than once (extra copies removed), and the same song present as several
  different files (you choose which to drop; at least one always stays).
  Safe fixes start ticked, anything that removes a song starts unticked.
  Applying makes a backup of every changed playlist first, refuses while
  MusicBee is running, and only ever edits playlist files. The Library tab
  reports tracks whose file is missing and songs that exist as several files
  (report only, CSV export); music files and MusicBee's library database are
  never touched.
- **MusicBee playlist doctor** — Traktor Sync and PowerAmp Sync now check the
  selected MusicBee playlists before syncing. Playlist entries that still point
  at the Soulseek staging folder (moved to the library since) are invisible in
  MusicBee's iTunes XML, so those tracks silently missed their playlists. The
  doctor matches each dead entry to the real library track by artist and title
  (only when exactly one track matches) and includes it for this sync; an
  optional "Repair playlists" button rewrites the `.mbp` files (backup in
  `%LOCALAPPDATA%\PipelineManager\playlist_backups`, refused while MusicBee is
  running). A "Check Playlists" button runs the same scan on demand, and
  `python modules/shared_musicbee_playlists.py scan|repair [--apply]` does it
  from the command line (dry run by default). New settings:
  `playlist_doctor_enabled`, `musicbee_playlists_dir`, `staging_roots`.
- **Traktor Sync keeps what Traktor still uses** — the "Delete removed tracks"
  step no longer deletes a DJ Library file that a Traktor playlist (e.g.
  "Preparation") still references, and moves everything else to
  `DJ Library\_Removed\<date>` instead of deleting it. Files a Traktor playlist
  references that are missing on disk (for example after a track rolled out of
  "Recently Added") are restored from MusicBee on the next sync. New settings:
  `protect_traktor_referenced`, `quarantine_removed`, `traktor_collection_path`.
- **Open in Darktable** — new Photo project action (first in the list, above
  Open export in IrfanView and RAW Cleanup) that imports the pictures directly in the
  project's root folder into Darktable — no subfolders, so `_export` stays
  out of the library — and shows them in the lighttable. Done with a small
  Lua script (`--luacmd`) because `darktable <folder>` crashes on
  Darktable 5.2.1 and only opens a collection without importing. Recursive
  import is switched off for that run only (`--conf`, not saved). Darktable
  allows one instance per library, so a message asks you to close it first
  if it is already open.
- **Open export in IrfanView** — new Photo project action (above RAW
  Cleanup, in both the project Actions panel and the project deck) that
  opens the first picture of the project's `_export` folder in IrfanView
  (the rest of the folder is then one arrow key away). IrfanView is located
  via PATH, its install folder, or the registry, and a message box explains
  if the folder is missing, has no pictures, or IrfanView isn't installed.
- `install.py` — a friendly first-run installer that takes a fresh machine
  to a working Pipeline Hub in six guided steps: prerequisites, Python
  packages, external tools (FFmpeg / FLAC / rclone via winget),
  environment (folders + drives + config), desktop shortcut, and a final
  doctor health check. Every step is idempotent and asks before touching
  anything. Use `--yes` for unattended, `--dry-run` to preview, or
  `--step STEP` to run a single phase.
- `requirements.txt` — single source of truth for Python deps. Both
  `install.py` and `install_dependencies.py` read it.
- `install_dependencies.py` now installs `pyexiv2` (previously listed in
  the README but missing from the installer) and uses
  `requirements.txt` when present.

### Fixed
- **The version number says which build this is** — it had stayed at 0.5.0 since January 2025, in
  the window title and in every profile backup's manifest. It is now raised with every change
  (see Version Numbering below), and `tests/test_version.py` fails when it doesn't match the
  newest entry here.
- **The installer asks for Python 3.9 or newer** — `install.py` and `setup_environment.py` accepted
  3.8, on which FastRack fails.
- **Setup works on a new computer again** — `setup_config.json.example`, which the installer copies to
  `setup_config.json`, had been renamed by accident, so the environment step stopped.
- **The docs describe the current code** — README, `docs/CONFIGURATION.md`,
  `docs/CONTRIBUTING.md`, `config/README.md` and `tests/README.md` no longer mention
  `CREATIVE_CATEGORIES` in the hub, `config/settings.py`, `.env` files, or scripts and tests that
  don't exist.
- **Passwords and API keys are no longer stored as plain text** — Publish Static's FTP
  passwords and the WooCommerce consumer key, consumer secret and monitor secret key were in
  JSON settings files, and so also in the daily profile backup. They are now kept in Windows
  Credential Manager (`FastRack:...` generic credentials, through the Windows API, with no extra
  package and nothing added to start-up), or on a Mac in the Keychain (through `keyring`, now in
  `requirements.txt` for macOS only). Their fields in the settings files stay empty. Values from
  before move there the first time each tool reads its settings; without a credential store they
  stay in the file as before. See `modules/shared_secrets.py`.
- **Publish Static offers FTP over TLS** — `ftpes` is the protocol for new sites, next to `sftp`.
  A site on plain `ftp`, which sends the password unencrypted, gets a warning in Settings and in
  the publish log; existing sites keep their protocol until you change it.
- **The monitor secret stays out of the shop's access logs** — FastRack sends it in an
  `X-Pipeline-Secret` header instead of the URL, and `pipeline-invoice-endpoint.php` reads that
  header and compares in constant time (`hash_equals`). An endpoint not updated yet still works:
  FastRack retries with the key in the URL and logs a warning to replace the file on the site.
- **Entering debug mode snapshots the invoice database safely** — it copied the database file and
  could miss an order the background check was writing at that moment, which leaving debug mode
  then lost. It now uses the same checked SQLite copy as the daily profile backup
  (`modules/shared_sqlite.py`).
- **Leaving debug mode restores the invoice database safely** — it replaced the database file even
  while the order check had it open, which could damage it. The snapshot is now checked and put
  back in one transaction. If that fails, debug mode stays active and the snapshot and test PDFs
  are kept, so you can try again; before, the snapshot was deleted anyway.
- **A failed upgrade of the invoice database is no longer hidden** — every error was taken to mean
  "column already exists". The database now records which upgrades it has had
  (`PRAGMA user_version`), each runs once, all in one transaction, and a locked or damaged
  database shows its error in the Invoice Manager and leaves the database as it was.
- **Old logs are removed** — daily log files older than 90 days are deleted when FastRack starts.
- **Two strings a future Python will reject** (invalid escape sequences) in Edit in Affinity and
  the outgoing invoices are fixed.
- **Settings and stores survive a crash, a damaged file or a locked one** — about 25 JSON files
  (rack_config.json, config.json with every tool's arguments, the project database before
  SQLite, sandbox tags, WooCommerce settings and processed orders, every tool's settings, a
  shoot's posted marks) were rewritten in place, so a crash or a reader at the wrong moment could
  leave half a file. They are now saved through `modules/shared_json_store.py`: written to a
  temporary file, flushed to disk and swapped in with one rename. Reading changed too. A damaged
  file is kept as `<name>.corrupt-<time>` (never overwritten) instead of silently giving way to
  defaults. A file that cannot be read (locked) is no longer replaced by those defaults on the
  next save: before, `config.json` was even overwritten straight away, and an unreadable project
  database was saved over empty. `processed_orders.json` and `setup_config.json` stay where they
  are when damaged: the order monitor stays off rather than handle every open order again, and
  the Drives tab no longer saves only the drive list over the whole setup file.
- **A tool no longer freezes when it writes a lot of errors** — the hub read a tool's error
  output only after its normal output had ended, so a tool that wrote more than a few KB of
  errors while running (repeated Tk callback tracebacks) stopped dead. Both are now read at the
  same time. Tools also write UTF-8 to the hub and the hub reads UTF-8: an emoji in a tool's
  output no longer fails in the tool or stops the hub from reading it. The first error line after
  a Python warning is no longer hidden along with the warning.
- **The tests no longer touch your profile** — the test suite read your real settings and wrote
  to your real `project_activity.json` (a test project "second" ended up there). Every profile
  path now follows `FASTRACK_APPDATA` when it is set, and the suite sets it to a temporary folder.
- A sidebar item added to FastRack after you saved your own sidebar layout now turns up where
  FastRack ships it (right after the item it ships after, or first) instead of at the end of its
  section; the items you arranged keep their order.
- Moving a project's folder into `_Personal` now makes it personal (flag and "Personal" client) on
  the next sync, also for a project moved before this fix; moving out leaves it as it was.
- Grid view: after a view with no projects, the top of every card in the first row (colour bar and
  name) was hidden behind an empty strip. The grid now draws only on its canvas.
- **Trackpad scrolling works everywhere the mouse wheel does** — on Windows and macOS, a
  two-finger swipe now scrolls every scrollable area: the side panels, project grids and lists,
  the left column, Settings pages, and the tables and logs in every tool. Scrolling is
  handled in one place (`modules/shared_wheel_scroll.py`): whatever scrollable area is under the
  pointer scrolls, by the pixel, so small trackpad movements are smooth and work in both
  directions (Windows tables used to scroll one way only). Scrolling over a dropdown or a tab
  bar now scrolls the page instead of changing the value or the tab. Scrolling in a dialog
  never moves the window behind it.
- **Refresh (F5) no longer deletes the project database** — it used to delete the database and
  import every project again, losing project notes, order links and archive history, and leaving an
  empty list if the scan failed. It now syncs: new folders are added, a project whose folder was
  moved (archived or restored in Explorer) keeps its row, and a project is only removed when its
  folder is really gone from a folder that could be read, so an unmounted drive or a sleeping NAS
  never empties the list. The scan runs on a worker thread, so the window no longer freezes.
- **Enter on a tool does what clicking its name does** — tools that can run directly now run on
  Enter, as they do on a click; Shift+Enter opens the tool's window, like the gear.
- **Key 3 selects all scopes**, as the shortcut docs said; it did nothing before.
- **SHORTCUTS.md matches the app** — 4/5/6 toggle Active/Sandbox/Archive, the scope is Personal/Work,
  Enter and Shift+Enter on tools, F5 per page, and the Sandbox row in the panel diagram.
- **Two-finger trackpad scrolling now works everywhere, not just in the left column** — with
  Tk 9 (as in the Python 3.14 install on the Mac) a trackpad swipe is no longer sent as
  `<MouseWheel>`, so every scrollable area that only listened for the mouse wheel ignored it: the
  Project Finder's grid view, the Sandbox browser's grid, and the Paths, Software Defaults,
  Drives, Startup Apps, Workstation Apps and Folder Templates tabs in Settings. They now scroll
  with the trackpad like the left column does (a real mouse wheel still works, and Tk 8.6 builds
  such as python.org's on Windows are unaffected). Wheel scrolling in Settings also no longer
  rounds small wheel steps down to nothing. The Project Finder grid also keeps scrolling after
  you have used the left column (picking a category used to remove its global wheel binding, so
  scrolling stopped working until FastRack was restarted); it is now bound on the window instead.
  The shared logic is in `shared_scrollable_frame.py` (`enable_canvas_scroll` for hand-built
  canvases).
- **FastRack logo now shows on macOS, in the header and as the app icon** — two separate causes.
  The header logo was missing whenever FastRack was started from `Fastrack.app` (Finder/Dock): the
  bundle's launcher script was run under Rosetta (x86_64), so the arm64 Pillow install failed to
  import and the header fell back to the "FD" text (terminal launches were fine). `make_shortcut.py`
  now pins the launcher to the architecture the packages were installed for (`arch -arm64`), and the
  log message now says why Pillow could not be imported. The app icon was missing because the bundle
  had no icon and the Dock showed Python's rocket: `make_shortcut.py` now builds
  `Resources/Fastrack.icns` from the new `assets/Fastrack_AppIcon.png` (the white logo on the theme's
  dark background, generated by `make_app_icon.py`), and the hub sets the same image as the Dock icon
  at startup. Re-run `python3 make_shortcut.py` once to regenerate `Fastrack.app`.
- **Environment Setup steps now open a Terminal window on macOS** — the buttons under Settings >
  General > Environment Setup started `setup_environment.py` as a background process on a Mac, where
  it has no usable stdin, so its yes/no questions ("Create these directories?") could not be answered.
  They now open a Terminal window, like the Workstation Apps installer does. Windows is unchanged.
- **Project Finder no longer freezes when you drag the grid-size slider on macOS** — the slider's
  command rebuilt the whole grid from inside the slider's own redraw; the rebuild ends in
  `update_idletasks()`, which redraws the slider, which ran the command again, without end. The grid is
  now rebuilt from the event loop, once per burst of slider movement (the setting is saved once too),
  and a rebuild that is requested while another one is running waits for it instead of starting inside
  it. Tests: `tests/test_project_explorer_grid.py`.
- **Project Finder finds and keeps projects on macOS** — its import scan built every folder as
  `<active base>\Visual` with a literal backslash, so none of its 18 active and 16 archive folders
  existed on a Mac and a refresh imported nothing; and the project database turned every `/` of a
  stored path into `\`, so even a found project would have been saved as a path that exists nowhere.
  Folders are now built with the system's separators and native macOS/Linux paths are stored as they
  are. WSL (`/mnt/d/...`) and Windows paths are handled exactly as before. Tests:
  `tests/test_project_paths_platform.py`.
- **Software and Launchers paths on macOS follow the Windows layout** — on Windows `P:` is
  `D:\_work\_PIPELINE` and the NAS "work" sync brings that folder to `~/_work`, so the Mac defaults are
  now `~/_work/_PIPELINE/Software` and `~/_work/_PIPELINE/Launchers` instead of the folders
  `~/_work/Software` and `~/_work/Launchers` that nothing created (which made the status log report two
  unreachable paths at every start). A config that still holds those old defaults is moved over once
  when it is loaded (logged, backup kept next to it), unless the old folder really exists.
- **Drive and path settings now work on macOS/Linux** — `subst` drive letters (`I:`, `M:`, `P:`, `F:`)
  only exist on Windows, but a new `rack_config.json` on a Mac was seeded from `setup_config.json`'s
  Windows values (`I:`, `D:\_work\Active`, `P:\Software`, ...). Every path then came out relative to the
  current folder (`I:/Visual`, `D:\_work\Active/Visual`), validation reported "Drive/path not found"
  everywhere, and literal `D:\_work\Active` folders could be created inside the repository.
  - The first-run seed ignores drive-letter and backslash values off Windows, so the platform defaults
    (`~/_work/Active`, `~/_work/Archive`, ...) stay in place.
  - An existing `rack_config.json` that already holds such values is repaired once when it is loaded off
    Windows: the drive, archive, work and software-sync paths fall back to the platform defaults (the work
    root follows the active base), the change is logged, and the old file is copied next to it as
    `rack_config.json.bak-windows-paths-<timestamp>` first. Nothing is deleted.
  - `get_work_path`, `get_active_path` and `get_archive_path` no longer return a relative or
    backslash path off Windows; a bad base falls back to the platform default.
  - Settings > Drives shows a note on macOS/Linux that `subst` letters are Windows-only, and the
    "Run Drives step now" button is disabled there instead of doing nothing.
  Windows behaviour is unchanged. Tests: `tests/test_rack_settings_platform.py`.
- **Traktor Playlist Sync import no longer copies stem links to the other machine** — tracks
  it adds to the destination's collection now have the stem bit cleared, since the stem files
  stay behind on the machine that generated them.
- **Coloured buttons are no longer plain white boxes on macOS** — on a Mac, a classic `tk.Button`
  is drawn as a native control that ignores its background and text colour, so a green or blue
  button showed up as a white rectangle. Every coloured button now goes through
  `make_button()` (new, in `shared_color_button.py`), which gives the stock Tk button on Windows
  and Linux exactly as before and a `ColorButton` on macOS. Fixed in the Rack Settings dialog,
  Sandbox browser, Project deck, Invoice Manager (primary/secondary/danger buttons and the debug
  banner), Dev Backup, Laragon Workspace, Resolume Sync, Publish Static, Publish to Webshop,
  PowerAmp Sync, Software Launcher, Software Config Sync, Format Genres, Format Titles and the
  shared styled form button. The list/grid view toggles in Project Tracker and the Sandbox
  browser (`make_toggle_button()`) show their blue selected state again on a Mac.
  `ColorButton` now also supports `relief`, `borderwidth`, `activebackground`/`activeforeground`
  hover colours, `disabledforeground`, `invoke()`, `flash()`, `config(command=...)` and a
  keyboard focus ring. A new test (`tests/test_color_button.py`) fails if a coloured raw
  `tk.Button` is added again.

### Changed
- **Categories and Operations are one keyboard context** — the arrows move through all their
  squares as one grid (Down from Photo/Web reaches Business/Data Manager, Up goes back, Left/Right
  run through every square), so W/S is no longer needed to cross between them; W/S now steps
  between that grid, Tools and the tracker. Both sit in one block with one focus bar; the
  Operations heading stays as a divider. The arrows also start from what is selected (the
  selection restored at startup, or the square you clicked) instead of from Sandbox.
- **The sidebar has one left edge** — "CATEGORIES", "OPERATIONS", every button and the Tools box
  start on the same line; the « fold handle sits in the gutter left of it (in the folded rail too,
  so it no longer jumps when folding). Rule for both side panels: text left-aligned on the content
  edge, fold handles on the outer edge.
- **"CATEGORIES" is a plain title, and something is always selected** — clicking the title used to
  clear the selection and show every project, with no visible sign of it; it now does nothing, like
  "OPERATIONS". Shift+click no longer removes the last selected square, and a first run (or a saved
  category that no longer exists) starts on Visual, so the sidebar never has nothing selected.
- **Sandbox's Selected Item panel opens like Selected Project** — with nothing selected, the prompt
  sits at the same height (the empty name line used to push it down) and the greyed-out
  "Show in Explorer" button is hidden until something is selected.
- **Data Map: Up/Down step through the datasets, and selecting no longer flashes** — with the Data
  page in front, D then Up/Down moves the selection (the arrows and Enter used to go to the project
  tracker hidden behind it). Selecting used to rebuild the whole map (~0.5 s, a visible flash); it
  now repaints the two rows and raises the dataset's prebuilt detail page (~10–20 ms).
- **One width for the right-hand panel on every page** — Selected Project, Selected Item (Sandbox)
  and Selected Dataset (Data Manager) share one definition (`modules/shared_side_panel.py`); the
  Data Manager's used to be up to 40 px wider. The folded left sidebar uses the same rail width.
- **The project list keeps itself up to date** — it syncs with the project folders shortly after
  startup and whenever the FastRack window comes back to the front (at most every 5 seconds), so a
  folder made, renamed or moved in Explorer or on another machine shows up without pressing F5.
- **Refresh (F5) refreshes the page you are on** — Projects sync with disk, Sandbox re-reads its
  folder, Business reloads the open section and Data re-reads the data map.
- **Faster switching between categories and panels** — the right-hand panels are built once and
  raised instead of rebuilt; each category's Tools list is kept (up to 12) and built ahead of time
  while the app is idle; the Tools box has a fixed height, so switching only swaps its rows; status
  lines from tools are written in batches.
- **First visits are fast with the keyboard too** — the Tools lists and the Data panel are built
  right after startup in small slices (one tool row or data-map row at a time), so this also happens
  while you are already navigating with WASD and the arrows; before, it waited for a pause in input
  that keyboard navigation never left. Data and Business come first. Business is built once input
  pauses for half a second; its WooCommerce monitor and invoice scan still only start when Business
  is first shown. Opening Business no longer imports invoice2data (~0.6 s): that now happens on the
  first scan of incoming invoices.
- Renamed the project from FastRak to **FastRack** throughout code, docs,
  and file names — `fastrak_hub.py` → `fastrack_hub.py`,
  `fastrak_project_explorer.py` → `fastrack_project_explorer.py`,
  `modules/rak_settings.py` → `modules/rack_settings.py`
  (`RakSettings` → `RackSettings`, `rak_config.json` → `rack_config.json`).
  Generic/outdated product titles ("Florian Dheer Pipeline", "Pipeline
  Manager") were unified under the single **FastRack** name, including the
  in-app `APP_NAME`, window title, and taskbar `AppUserModelID`
  (`floriandheer.fastrak` → `floriandheer.fastrack`). Existing pinned
  shortcuts should be regenerated via `python make_shortcut.py`.
- README, `docs/QUICK_START.md`, and `docs/INSTALLATION.md` restructured
  around `python install.py` as the single entry point. Removed the
  stale `fastrack_launcher.vbs` reference (the file never existed).
- Folder structure creators consolidated into a single manifest-driven
  `GenericFolderStructureCreator`. Adding a new project subtype is now a
  one-entry change in `pipeline_categories.CATEGORIES`. Outliers (Photo,
  Physical) are handled by small extension classes in
  `modules/folder_structure_extensions/`.
- All category metadata (colors, emojis, display names, subtypes, menu
  scripts, legacy project_type aliases) consolidated into a single nested
  `CATEGORIES` dict in `modules/pipeline_categories.py`. Adding or editing
  a category is now a one-place change; everything else (registry, color
  table, archive routing, menu tree, project_type lookup) is derived.
- Audio folder-creator subtype renamed `Audio` → `PROD`; new projects write
  `project_type="Audio-Production"`. Legacy DB rows with `"Audio"` resolve
  via the alias index.
- Audio `DJ` is now a registered subtype carrying its own menu scripts.

### Removed
- 9 legacy per-subtype creator scripts in
  `modules/PipelineScript_*_FolderStructure*.py`.
- `modules/folder_structure_manifest.py` (data moved into `pipeline_categories.py`).
- Inline `CATEGORY_COLORS`, `PROJECT_TYPES`, `ARCHIVE_CATEGORIES` definitions
  in `fastrack_project_explorer.py` and the duplicate `CATEGORY_COLORS` in
  `ui_theme.py`. All now derive from `pipeline_categories.CATEGORIES`.

## [0.5.0] - 2025-01-27

### Added
- Professional project structure with proper documentation
- Comprehensive README.md with installation and usage instructions
- .gitignore file for version control
- LICENSE file
- CHANGELOG.md for version tracking
- docs/, tests/, and config/ directories for better organization
- Documentation: INSTALLATION.md, CONFIGURATION.md, CONTRIBUTING.md, QUICK_START.md
- Organized assets into dedicated folder

### Changed
- Updated requirements.txt to include missing pyexiv2 dependency
- Removed unused web framework dependencies (FastAPI, uvicorn, etc.)
- Cleaned up requirements to only include actively used packages
- Moved logo and favicon to assets/ directory
- Reorganized project to follow Python best practices

### Fixed
- Missing pyexiv2 dependency that caused metadata scripts to fail

## [0.4.0] - 2024-10-18

### Added
- Professional dark-themed UI
- Category-based script organization
- Multi-threaded script execution
- Enhanced error handling and logging

### Changed
- Reorganized scripts into category-based structure
- Improved user experience with better visual feedback

## [0.3.0] - 2024-09-03

### Added
- Initial pipeline manager with GUI
- Basic script launcher functionality
- Core pipeline scripts for various workflows
- Enhanced dependency installer

---

## Version Numbering

- **Major version** (X.0.0): Incompatible API changes or major redesigns
- **Minor version** (0.X.0): New features, backwards compatible
- **Patch version** (0.0.X): Bug fixes, backwards compatible

Every commit that changes what FastRack does gets its own number, so the window title and the
profile backups identify the build:

1. Add a `## [X.Y.Z] - YYYY-MM-DD` section at the top of this file (no "Unreleased" section).
2. Set `APP_VERSION` in `modules/ui_pipeline_categories.py` to the same number.

Commits that only touch docs or tests don't need one.
