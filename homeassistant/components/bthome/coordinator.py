"""The BTHome Bluetooth integration."""

from collections.abc import Callable
from logging import Logger
from typing import override

from bthome_ble import BTHomeBluetoothDeviceData, SensorUpdate

from homeassistant.components.bluetooth import (
    FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS,
    MONOTONIC_TIME,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_advertisement_restored,
    async_clear_advertisement_history,
)
from homeassistant.components.bluetooth.passive_update_processor import (
    PassiveBluetoothDataProcessor,
    PassiveBluetoothProcessorCoordinator,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback

from .const import CONF_SLEEPY_DEVICE
from .types import BTHomeConfigEntry


class BTHomePassiveBluetoothProcessorCoordinator(
    PassiveBluetoothProcessorCoordinator[SensorUpdate]
):
    """Define a BTHome Bluetooth Passive Update Processor Coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        logger: Logger,
        address: str,
        mode: BluetoothScanningMode,
        update_method: Callable[[BluetoothServiceInfoBleak], SensorUpdate],
        device_data: BTHomeBluetoothDeviceData,
        discovered_event_classes: set[str],
        entry: BTHomeConfigEntry,
        last_processed: dict[str, tuple[dict[str, bytes], float]],
        connectable: bool = False,
    ) -> None:
        """Initialize the BTHome Bluetooth Passive Update Processor Coordinator."""
        super().__init__(hass, logger, address, mode, update_method, connectable)
        self.discovered_event_classes = discovered_event_classes
        # Service data and time last processed per address, kept across reloads
        self.last_processed = last_processed
        self.device_data = device_data
        self.entry = entry
        # Track whether we've already logged the encryption downgrade this session.
        self.encryption_downgrade_logged = False
        self.replaying = False
        self.paused = False

    @property
    def sleepy_device(self) -> bool:
        """Return True if the device is a sleepy device."""
        return self.entry.data.get(CONF_SLEEPY_DEVICE, self.device_data.sleepy_device)  # type: ignore[no-any-return]

    @callback
    @override
    def async_start(self) -> CALLBACK_TYPE:
        """Start the coordinator, flagging the history it replays."""
        self.replaying = True
        try:
            return super().async_start()
        finally:
            self.replaying = False

    @callback
    @override
    def _async_handle_bluetooth_event(
        self, service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        """Handle a Bluetooth event."""
        # Restored however old it is, so it doesn't prove the device is still there
        if (
            self.replaying
            and not self.sleepy_device
            and async_advertisement_restored(self.hass, service_info)
            and MONOTONIC_TIME() - service_info.time
            > FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS
        ):
            # Otherwise the same packet, heard live, isn't new data
            async_clear_advertisement_history(self.hass, self.address)
            self._async_handle_unavailable(service_info)
            return
        super()._async_handle_bluetooth_event(service_info, change)


class BTHomePassiveBluetoothDataProcessor[_T](
    PassiveBluetoothDataProcessor[_T, SensorUpdate]
):
    """Define a BTHome Bluetooth Passive Update Data Processor."""

    coordinator: BTHomePassiveBluetoothProcessorCoordinator
