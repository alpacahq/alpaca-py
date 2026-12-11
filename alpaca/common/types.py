from typing import Any, Dict, List, Optional, Tuple, Union

RawData = Dict[str, Any]

#: HTTP timeouts in seconds. Numbers must be positive and at most 2,147,483.647.
#:
#: - ``timeout=5.0`` sets both timeouts to five seconds.
#: - ``timeout=(2.0, 5.0)`` sets two seconds to connect (first) and five
#:   seconds to wait for data during a read (second).
#: - ``timeout=(2.0, None)`` disables the read timeout. In either position,
#:   ``None`` disables that timeout.
#:
#: Omit the argument or pass ``timeout=None`` to use the client's defaults.
RequestTimeout = Union[float, Tuple[Optional[float], Optional[float]]]

# TODO: Refine this type
HTTPResult = Union[dict, List[dict], Any]
Credentials = Tuple[Optional[str], Optional[str], Optional[str]]
