# ui/bringup.py
from nicegui import ui

from testerkit.ui import channel_data, create_layout, page_header, page_layout


@ui.page("/bringup")
def bringup():
    create_layout("Bring-up")
    with page_layout():
        page_header("Bring-up", icon="speed")
        with ui.card().classes("w-96"):
            ui.label("Rail voltage, 0 to 5 V")
            reading = ui.label("No reading yet")
            gauge = ui.echart(
                {
                    "series": [
                        {
                            "type": "gauge",
                            "min": 0,
                            "max": 5,
                            "detail": {"show": False},
                            "data": [],
                        },
                    ]
                }
            )

    def show(sample):
        reading.text = f"{sample.value:.3f} V at {sample.received_at.astimezone():%H:%M:%S}"
        gauge.options["series"][0]["data"] = [{"value": sample.value}]
        gauge.update()

    channel_data("dmm.dc_voltage").subscribe(show)
