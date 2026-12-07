# Import widgets
from PyQt6.QtWidgets import QTextBrowser
from PyQt6.QtWidgets import QVBoxLayout
from PyQt6.QtWidgets import QWidget


# Help tab explaining the normal app workflow
class HowToUseTab(QWidget):
    # Create tab
    def __init__(self):
        # Initialize QWidget
        super().__init__()

        # Build UI
        self.build_ui()

    # Build UI widgets
    def build_ui(self) -> None:
        # Main layout
        main_layout = QVBoxLayout(self)

        # Read-only help text
        help_text = QTextBrowser()
        help_text.setOpenExternalLinks(True)
        help_text.setHtml(
            r"""
            <h2>Set up a KiCad project</h2>
            <ol>
              <li>Create or open the project in KiCad so it has a
                  <code>.kicad_pro</code> file. Close KiCad while setting up
                  the libraries for the first time.</li>
              <li>In <b>Configuration</b>, set <b>KiCad project root</b> to the
                  folder containing that file. Set <b>Downloads/watch folder</b>
                  to the folder where you save your component ZIPs.</li>
              <li>Enter a <b>Library name</b> and click <b>Save Configuration</b>.
                  The app creates or reuses a symbol library and a footprint
                  library with that name in the project.</li>
            </ol>

            <h2>Import a component and place it in KiCad</h2>
            <ol>
              <li>Download the component in KiCad ZIP format. To find a ZIP
                  through the app, enter a part number in <b>Search</b>, pick a
                  provider, and click <b>Search</b>. Select a result and click
                  <b>Open Selected</b> to download the ZIP from the provider.</li>
              <li>In <b>Import ZIP</b>, select the ZIP from the downloads list
                  or click <b>Browse</b>. Click <b>Import ZIP</b> and check the
                  import log for the result.</li>
              <li>Open your schematic in KiCad. In <b>Add Symbol</b>, find the
                  part by name or under your library name and place it. When
                  the app matches a footprint from the ZIP, it links the
                  footprint to the symbol.</li>
            </ol>
            <p>
              The app adds the assets supplied in the ZIP, including symbols,
              footprints, 3D models, and datasheets. It backs up existing
              library files before changing them and skips duplicate components
              in each destination library.
            </p>

            <h2>Import new downloads automatically</h2>
            <p>
              In <b>Configuration</b>, enable <b>Automatically import new ZIP
              files from watched folder</b>. While the app is running, it
              waits for each new ZIP in <b>Downloads/watch folder</b> to finish
              downloading, then imports it into the configured libraries. Use
              <b>Import ZIP</b> for files already in the folder when watching
              starts or to retry an import.
            </p>
            <p>
              If a system tray is available, minimize the window or click
              <b>X</b> to keep watching in the tray. To stop the app, right-click
              the tray icon and choose <b>Exit</b>. Enable
              <b>Start automatically on login</b> to launch the app when you
              sign in.
            </p>

            <h2>Share a library across KiCad projects</h2>
            <p>
              Enable <b>Also import components into a KiCad global library</b>
              to import each ZIP into both the current project library and a
              personal library you can use in other projects.
            </p>
            <ul>
              <li>The <b>Global library folder</b> stores the component files.
                  Choose a folder outside the project.</li>
              <li>The <b>Global library name</b> is the name you see in KiCad.
                  It can differ from the project library name.</li>
              <li>The <b>KiCad global config folder</b> contains
                  <code>sym-lib-table</code> and <code>fp-lib-table</code>.
                  The app updates those tables to point to your global
                  library. Typical KiCad 10 locations are
                  <code>%APPDATA%\kicad\10.0</code> on Windows and
                  <code>~/.config/kicad/10.0</code> on Linux.</li>
            </ul>

            <h3>Choose the KiCad version</h3>
            <p>
              The detected path appears in <b>KiCad global config folder</b>.
              In automatic mode, the app checks before each import and uses
              the newest KiCad version with both library tables. If KiCad 9
              and 10 both have their tables set up, it picks KiCad 10. Use
              <b>Browse</b> to stay with a specific version or <b>Auto-detect</b>
              to refresh the path and return to automatic mode.
            </p>
            <p>
              If the importer asks you to confirm a folder saved by an earlier
              version, choose <b>Keep Folder</b> to keep using it or
              <b>Auto-detect</b> to follow the newest version with both tables.
              The app remembers your choice. Retry any blocked ZIP from
              <b>Import ZIP</b>.
            </p>
            <p>
              If no folder is found, open KiCad's Symbol Editor and Footprint
              Editor and complete their global library setup. Then retry the
              ZIP from <b>Import ZIP</b>.
            </p>

            <h2>Choose how imported symbols look</h2>
            <p>
              In <b>Symbol Style</b>, enable <b>Apply formatting</b> to
              standardize details such as text size and body outline. Turn
              formatting off to keep the provider's original style.
              <b>Use default colors</b> lets KiCad's theme determine the body
              colors. Clear that checkbox to choose your own body line and
              fill colors. The preview updates as you edit, and changes save
              automatically.
            </p>

            <h2>Refresh KiCad's library list</h2>
            <ul>
              <li>If <b>Add Symbol</b> was already open during the import,
                  close and reopen it to refresh the list.</li>
              <li>If the importer just registered a new project or global
                  library, close and reopen KiCad so it reloads the
                  library tables.</li>
            </ul>
            """
        )

        # Add help text
        main_layout.addWidget(help_text)
