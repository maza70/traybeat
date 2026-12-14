import copy
import json
import logging as _logging
import os
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

from dacite import Config, from_dict

from traybeat.lib.tb_const import CONFIG_PATH
from traybeat.lib.tb_exception import TB_Exception
from traybeat.lib.tb_i_core import TB_Config, TB_StartupConfig, TB_StationEntry, TB_StationType, TB_TraybeatConfig


class TB_AppConfig:
    _logger = _logging.getLogger(__name__)

    def __init__(
        self,
        startup_cfg: TB_StartupConfig,
    ) -> None:
        self._config: TB_TraybeatConfig
        self._app_config: TB_Config  # virutal configuration with a mix from startup parameters and saved
        self._startup_cfg: TB_StartupConfig = startup_cfg

        self._config_flat_list: dict[str, TB_StationEntry] = {}
        self._config_file: Path = Path(CONFIG_PATH, "traybeat_config.json")

    @property
    def config_file(self) -> Path:
        return self._config_file

    @property
    def full_cfg(self) -> TB_TraybeatConfig:
        return self._config

    @property
    def stations_cfg(self) -> list[TB_StationEntry]:
        return self._config.stations

    @property
    def app_cfg(self) -> TB_Config:
        return self._app_config

    def initialize(self) -> None:
        CONFIG_PATH.mkdir(parents=True, exist_ok=True)

    def load_config(self):
        old_file = Path(CONFIG_PATH, "stations.json")
        if old_file.exists():
            os.rename(old_file, self._config_file)  # rename old config

        self._logger.info(f"Load stations config from:{self._config_file}")
        if not self._config_file.exists():
            self._logger.info("No stations config found create one from defaults.")
            self._config = copy.deepcopy(INIT_CONFIG)
        else:
            self._config = self._load_Config(self._config_file)
        if self._validateStationConfig(self._config):
            # stations ar changed by the check (uuid added)
            self.save_config()
        self._app_config = copy.deepcopy(self._config.config)
        # override with the commandline params when set

        if self._startup_cfg.icon_theme is not None:
            self._app_config.icon_theme = self._startup_cfg.icon_theme
        if self._startup_cfg.play is not None:
            self._app_config.autoplay_on_start = self._startup_cfg.play
        if self._startup_cfg.webserver_bind is not None:
            self._app_config.http_bind = self._startup_cfg.webserver_bind
        if self._startup_cfg.webserver_port is not None:
            self._app_config.http_port = self._startup_cfg.webserver_port
        if self._startup_cfg.websocket_bind is not None:
            self._app_config.ws_bind = self._startup_cfg.websocket_bind
        if self._startup_cfg.websocket_port is not None:
            self._app_config.ws_port = self._startup_cfg.websocket_port

    def _load_Config(self, path: str | Path) -> TB_TraybeatConfig:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return from_dict(
            data_class=TB_TraybeatConfig,
            data=data,
            config=Config(
                type_hooks={
                    TB_StationType: TB_StationType,
                },
                check_types=True,
                strict=False,
            ),
        )

    def apply_full_config(self, stationConfig: TB_TraybeatConfig):
        self._validateStationConfig(stationConfig)
        self._config = stationConfig
        self.save_config()

    def save_config(self):
        self._save_config(self._config, self._config_file)

    def _save_config(self, stationConfig: TB_TraybeatConfig, path: str | Path):
        with open(path, "w", encoding="utf-8") as configFile:
            json.dump(asdict(stationConfig), configFile, indent=2)

    def _validateStationConfig(self, stations: TB_TraybeatConfig) -> bool:
        """validate the current station configuration"""
        self._logger.info("Validate station config.")

        # check if a unique id not given, set then the unique id and save the config
        @dataclass
        class UserData:
            hasChanged: bool

        self._config_flat_list.clear()

        def entryCallback(entry: TB_StationEntry, userData: object):

            if entry.uniqueId == "":
                entry.uniqueId = str(uuid.uuid4())
                cast(UserData, userData).hasChanged = True
            if entry.type == TB_StationType.FOLDER and entry.caption is None:
                raise TB_Exception("Folder need a caption!")
            if entry.type == TB_StationType.PLAYLIST and (entry.caption is None or entry.path is None):
                raise TB_Exception("A playlist entry need a caption and a path to the m3u playlist!")
            if entry.type == TB_StationType.WEBRADIO and (entry.caption is None or entry.url is None):
                raise TB_Exception("A webradio entry need a caption and a url!")
            self._config_flat_list[entry.uniqueId] = entry

        userdata = UserData(hasChanged=False)
        self.traverseStations(stations, lambda entry, data: entryCallback(entry, data), userdata)
        return userdata.hasChanged

    def traverseStations(
        self,
        config: TB_TraybeatConfig,
        callback: Callable[[TB_StationEntry, object], None],
        userData: object = None,
    ):
        self._traverseStations(config.stations, callback, userData)

    def _traverseStations(
        self,
        stations: list[TB_StationEntry],
        callback: Callable[[TB_StationEntry, object], None],
        userData: object,
    ):

        for station in stations:
            callback(station, userData)
            if station.items is not None:
                self._traverseStations(station.items, callback, userData)

    def get_station_by_id(self, id: str) -> TB_StationEntry | None:
        return self._config_flat_list.get(id, None)

    def get_next_station(self, currentId: str | None, type: TB_StationType) -> TB_StationEntry | None:
        stations = list(self._config_flat_list.values())
        index = next((i for i, station in enumerate(stations) if station.uniqueId == currentId), None)
        if index is None:
            return None

        # search after the current
        nextStation = next(
            (station for station in stations[index + 1 :] if station.type == type),
            None,
        )
        if nextStation is None:
            # search from begin
            nextStation = next(
                (station for station in stations if station.type == type),
                None,
            )

        return nextStation

    def get_previous_station(self, currentId: str | None, type: TB_StationType) -> TB_StationEntry | None:
        stations = list(self._config_flat_list.values())
        index = next((i for i, station in enumerate(stations) if station.uniqueId == currentId), None)
        if index is None:
            return None

        # Search before the current
        previousStation = next((station for station in reversed(stations[:index]) if station.type == type), None)
        if previousStation is None:
            # Search from end
            previousStation = next((station for station in reversed(stations) if station.type == type), None)

        return previousStation


INIT_CONFIG = TB_TraybeatConfig(
    config=TB_Config(),
    stations=[
        TB_StationEntry(
            type=TB_StationType.WEBRADIO,
            caption="80s80s",
            url="https://regiocast.streamabc.net/regc-80s80smweb2517500-mp3-192-1672667",
            imageUrl="https://upload.80s80s.de/production/static/1697296555757/icons/icon_512.ewwAEi8A30w.png",
        ),
        TB_StationEntry(
            type=TB_StationType.WEBRADIO,
            caption="Deutschlandfunk",
            url="https://st01.sslstream.dlf.de/dlf/01/128/mp3/stream.mp3?aggregator=web",
            imageUrl="https://www.deutschlandfunk.de/static/img/deutschlandfunk/icons/apple-touch-icon-128x128.png",
        ),
        TB_StationEntry(type=TB_StationType.SEPARATOR),
        TB_StationEntry(
            type=TB_StationType.WEBRADIO,
            caption="POWER 106",
            url="https://14943.live.streamtheworld.com/KPWRAAC.aac",
            imageUrl="https://upload.wikimedia.org/wikipedia/en/8/81/KPWR_Los_Angeles_Power_106_FM_logo.jpg",
        ),
        TB_StationEntry(
            type=TB_StationType.WEBRADIO,
            caption="BigFm",
            url="https://stream.bigfm.de/deutschland/mp3-128/stream.bigfm.de",
            imageUrl="https://image.atsw.de/atsw/production/2024-12/1200x1200_px.jpg?width=360&height=360",
        ),
        TB_StationEntry(
            type=TB_StationType.FOLDER,
            caption="Playlists",
            items=[
                TB_StationEntry(
                    type=TB_StationType.PLAYLIST,
                    caption="Sample Playlist",
                    volumeDelta=3,
                    path="${HOME}/music/playlist/06_Top.m3u",
                )
            ],
        ),
    ],
)
