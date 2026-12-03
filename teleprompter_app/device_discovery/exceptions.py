"""Device-discovery errors with user-facing context."""


class DeviceDiscoveryError(RuntimeError):
    """Base error for discovery backends."""


class BackendUnavailableError(DeviceDiscoveryError):
    """Raised when a selected backend cannot be loaded on this machine."""


class BackendInitializationError(DeviceDiscoveryError):
    """Raised when an available backend fails during initialization."""
