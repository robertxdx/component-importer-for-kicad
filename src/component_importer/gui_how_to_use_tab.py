# Import widgets
from PyQt6.QtWidgets import QTextBrowser
from PyQt6.QtWidgets import QHBoxLayout, QPushButton
from component_importer import gui_design as ui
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
        main_layout = ui.page(self, "How to use", "From setting up a library to placing your first component.")
        columns = QHBoxLayout()
        columns.setSpacing(16)
        main_layout.addLayout(columns, 1)
        contents, topics = ui.card("Topics", "book")
        topics.setSpacing(5)
        columns.addWidget(contents)

        # Read-only help text
        help_text = QTextBrowser()
        help_text.setOpenExternalLinks(True)
        help_text.document().setDocumentMargin(24)
        self.browser = help_text
        self.content = r"""
            <h2><a name="project"></a>Set up a KiCad project</h2>
            <ol>
              <li>Create or open the project in KiCad so it has a
                  <code>.kicad_pro</code> file. Close KiCad while setting up
                  the libraries for the first time.</li>
              <li>In <b>Configuration</b>, set <b>KiCad project root</b> to the
                  folder containing that file, and set <b>Downloads / watch folder</b>
                  in the <b>Automation</b> card to the folder where you save your
                  component ZIPs.</li>
              <li>Enter a <b>Library name</b>. Changes in Configuration save
                  automatically: the app creates or reuses a symbol library and a
                  footprint library with that name in the project.</li>
            </ol>

            <h2><a name="search"></a>Find a part on LCSC</h2>
            <p>
              In <b>Search</b>, choose <b>Catalog</b> and enter an LCSC number such as <code>C6186</code>
              for a direct lookup, or try
              <code>buck 3.3v</code> for fixed-output converters and
              <code>10k ohm 0603</code> for resistors. No API key is required.
              Press Enter or click <b>Search</b>. Clear the box to see example
              searches and run a recent query again.
            </p>
            <p>
              Specifications accept ranges: <code>100nF 16V+ 0402</code>,
              <code>cap &lt;=10V</code> or <code>10k..100kΩ 0603</code>.
              Metric SMD sizes such as <code>1608</code> are understood as
              their imperial equivalent (<code>0603</code>).
            </p>
            <p>
              The <b>JLC tier</b> column marks parts JLCPCB assembles as
              <b>Basic</b> or <b>Preferred</b>. Open <b>JLC assembly</b> to
              show only <b>Basic / Preferred</b> parts or parts <b>In JLC stock</b>.
              The count shows how many matches remain.
            </p>
            <p>
              Use <b>Sort by</b> to order matches by name, price, package or
              stock. Click the <b>JLC tier</b> heading to sort by tier.
              Use the arrow to reverse the order.
            </p>
            <p>
              Click <b>JLC stock</b> for highest stock first or <b>JLC price</b>
              for lowest price first. Click again to reverse the order.
              These estimates come from JLCSearch,
              which covers part of the catalog. Select a row to see LCSC stock,
              quantity pricing and the datasheet. Check the specifications there.
              If a part is missing, use <b>LCSC website</b>.
            </p>
            <p>
              Press <b>Add to favorites</b> in the details panel to pin a part.
              Pinned parts get a star in results, and the <b>Favorites</b> tab
              lists them with their current LCSC stock and
              starting price, refreshed from LCSC each time you open it. Each
              pinned part has a tick box and <b>Select all</b> ticks them all;
              the blue <b>Import selected to KiCad</b> button imports the ticked
              parts and is disabled while nothing is ticked.
              Click <b>Remove selected</b> and confirm to remove checked parts
              from Favorites only. This keeps your BOM and KiCad libraries intact. The
              <b>BOM</b> column shows the BOM quantity of a pinned part and
              <b>Remove from BOM</b> takes it out of the BOM.
            </p>
            <p>
              Switch between <b>Catalog</b>, <b>Favorites</b> and <b>BOM</b>
              at the top of the page. Returning to <b>Catalog</b> runs the last query again.
            </p>
            <p>
              To build a bill of materials, type the quantity next to
              <b>Add to BOM</b> in the details panel and press the button.
              The <b>BOM</b> tab lists every line with its
              quantity, LCSC stock and unit price for that quantity. Each line has a tick box
              and the quantity can be edited in the table. Use <b>Select all</b>,
              <b>Delete selected</b> to remove the ticked lines, or the blue
              <b>Import selected to KiCad</b> button, which imports just the
              ticked parts (it stays disabled until a line is ticked). <b>Export
              CSV</b> saves the BOM, with unit prices and line totals, to a
              file; <b>Import CSV</b> adds or updates lines from a CSV with
              LCSC numbers and quantities (for example a JLCPCB BOM or a file
              exported here). Your BOM is saved
              between sessions and its stock and price refresh from LCSC when
              the view opens. <b>Total BOM cost</b> above the table
              shows the USD estimate for all priced lines, using
              the LCSC price break for each line's quantity. A dash means no
              prices are available yet. The <b>Unit
              price</b> column shows the price used. Changing a quantity
              updates both. Shipping, taxes and assembly are not included.
            </p>
            <p>
              Select a row to preview its EasyEDA symbol, footprint and 3D model.
              Click a preview to enlarge it. Scroll to zoom, drag a drawing to pan,
              or drag the model to rotate it. Use <b>Reset</b> to fit the view.
              Previews do not save ZIPs or change your KiCad libraries.
            </p>

            <h2><a name="place"></a>Import a component and place it in KiCad</h2>
            <ol>
              <li>In <b>Search</b>, select a part and click <b>Import to KiCad</b>.
                  The app downloads the EasyEDA symbol, footprint and available
                  3D models into a ZIP in your <b>Downloads / watch folder</b>
                  and imports it into your libraries straight away.</li>
              <li>Wait for the import confirmation. Progress and any failure
                  are written to the <b>Activity log</b> at the bottom; a failure
                  opens it automatically. EasyEDA can briefly limit requests
                  from one computer (HTTP 403): the app retries, and if it still
                  fails, wait a minute and try again. Use <b>Manual Import</b>
                  only for KiCad ZIPs you already have or downloaded yourself.</li>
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

            <h2><a name="auto"></a>Import new downloads automatically</h2>
            <p>
              In <b>Configuration</b>, enable <b>Automatically import new ZIP files</b>. While the app is running, it
              waits for each new ZIP in <b>Downloads / watch folder</b> to finish
              downloading, then imports it into the configured libraries. Use
              <b>Manual Import</b> for files already in the folder when watching
              starts or to retry an import.
            </p>
            <p>
              If a system tray is available, minimize the window or click
              <b>X</b> to keep watching in the tray. To stop the app, right-click
              the tray icon and choose <b>Exit</b>. Enable
              <b>Start automatically on login</b> to launch the app when you
              sign in.
            </p>

            <h2><a name="global"></a>Share a library across KiCad projects</h2>
            <p>
              Enable <b>Enable global imports</b>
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
              <b>Manual Import</b>.
            </p>
            <p>
              If no folder is found, open KiCad's Symbol Editor and Footprint
              Editor and complete their global library setup. Then retry the
              ZIP from <b>Manual Import</b>.
            </p>

            <h2><a name="style"></a>Choose how imported symbols look</h2>
            <p>
              The moon or sun in the top bar switches the importer's theme.
              The app remembers your choice. KiCad uses its own theme.
            </p>
            <p>
              In <b>Symbol Style</b>, enable <b>Apply formatting</b> to
              standardize details such as text size and body outline. Turn
              formatting off to keep the provider's original style.
              <b>Use default colors</b> lets KiCad's theme determine the body
              colors. Clear that checkbox to choose your own body line and
              fill colors. The preview updates as you edit, and changes save
              automatically.
            </p>

            <h2><a name="refresh"></a>Refresh KiCad's library list</h2>
            <ul>
              <li>If <b>Add Symbol</b> was already open during the import,
                  close and reopen it to refresh the list.</li>
              <li>If the importer just registered a new project or global
                  library, close and reopen KiCad so it reloads the
                  library tables.</li>
            </ul>
            """

        for anchor, name in (
            ("project", "Project setup"),
            ("search", "Search LCSC"),
            ("place", "Import and place"),
            ("auto", "Automatic imports"),
            ("global", "Global libraries"),
            ("style", "Symbol style"),
            ("refresh", "Refresh KiCad"),
        ):
            link = QPushButton(name)
            link.setObjectName("topic")
            link.clicked.connect(lambda checked, target=anchor: help_text.scrollToAnchor(target))
            topics.addWidget(link)
        topics.addStretch()
        columns.addWidget(help_text, 1)

    def apply_theme(self, theme):
        browser = self.browser
        position = browser.verticalScrollBar().value()
        browser.document().setDefaultStyleSheet("""
            h2 { font-size: 15pt; font-weight: 600; color: %(title)s; margin-top: 26px; }
            h3 { font-size: 12pt; font-weight: 600; color: %(title)s; }
            p, li { color: %(text)s; line-height: 145%%; margin-bottom: 8px; }
            code { color: %(accent)s; background-color: %(tint)s; }
        """ % theme)
        browser.setHtml(self.content)
        browser.verticalScrollBar().setValue(position)
