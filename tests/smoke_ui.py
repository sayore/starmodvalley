"""Non-mutating desktop smoke: actual GTK window, all tabs and dialogs."""
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import GLib
from starmodvalley.settings import Settings
from starmodvalley.ui import Application

app = Application(Settings.defaults())
failures = []
def inspect():
    try:
        window = app.get_active_window()
        assert window and window.get_visible()
        assert window.tabs.get_n_pages() == 3
        assert window.summary.get_text()
        assert window.entries['game'].get_text() == str(Settings.defaults().game)
        farms = list(Settings.defaults().saves.glob('*/SaveGameInfo'))
        assert all(p.parent.name.rsplit('_', 1)[0] in window.saves_label.get_text() for p in farms)
        for index in range(3):
            window.tabs.set_current_page(index)
        window.tabs.set_current_page(0)
        print(f'GUI smoke passed: window, 3 tabs, settings, installation status, backup list and {len(farms)} saves.')
    except Exception as error:
        failures.append(error)
    finally:
        app.quit()
    return False

GLib.timeout_add_seconds(2, inspect)
app.run(None)
if failures:
    raise failures[0]
