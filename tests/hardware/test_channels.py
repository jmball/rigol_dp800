# SPDX-License-Identifier: GPL-3.0-or-later

"""Channel and parent API round trips for each requested physical channel."""

import math

import pytest

pytestmark = pytest.mark.hardware


@pytest.fixture(params=[1, 2, 3], ids=lambda number: f"CH{number}")
def channel_number(request, bench_config):
    if request.param not in bench_config.channels:
        pytest.skip("channel absent from model or excluded by --hardware-channels")
    return request.param


@pytest.fixture
def channel(hardware, channel_number):
    return hardware.channels[channel_number]


def test_channel_limits(channel):
    for limits, setpoint in (
        (channel.voltage_limits, channel.voltage),
        (channel.current_limits, channel.current),
    ):
        assert isinstance(limits, tuple) and len(limits) == 2
        minimum, maximum = limits
        assert all(math.isfinite(value) for value in limits)
        assert minimum < maximum
        assert minimum <= setpoint <= maximum


def test_out_of_range_setpoints_are_rejected_locally(hardware, channel):
    # The instrument would silently ignore these; the driver checks the bounds
    # it reports and sends nothing, so the setpoints are unchanged.
    for name, limits in (
        ("voltage", channel.voltage_limits),
        ("current", channel.current_limits),
    ):
        before = getattr(channel, name)
        minimum, maximum = limits
        beyond = maximum + 1 if maximum > 0 else minimum - 1
        with pytest.raises(ValueError, match="settable range"):
            setattr(channel, name, beyond)
        assert getattr(channel, name) == before
    assert hardware.get_errors() == []


def test_step_past_a_bound_is_rejected_locally(hardware, channel):
    # The instrument would silently ignore an UP/DOWN step that crosses a bound.
    number = channel.channel
    step = hardware.get_voltage_step(number)
    before = channel.voltage
    minimum, maximum = channel.voltage_limits
    hardware.set_voltage_step(0.1, number)
    try:
        if before - 0.1 < minimum:
            direction = "DOWN"
        elif before + 0.1 > maximum:
            direction = "UP"
        else:
            pytest.skip("setpoint is not within one step of a bound")
        with pytest.raises(ValueError, match=f"Voltage {direction} from"):
            channel.voltage = direction
        assert channel.voltage == before
    finally:
        hardware.set_voltage_step(step, number)
    assert hardware.get_errors() == []


def select_channel(supply, config, number):
    if config.supports("multi_channel"):
        supply.selected_channel = number


def original_selection(supply, config):
    return supply.selected_channel if config.supports("multi_channel") else None


def original_sense(channel, config):
    return (
        channel.sense_enabled
        if config.supports("remote_sense", channel.channel)
        else None
    )


def test_setpoints_and_apply(hardware, channel, bench_config):
    number = channel.channel
    original_voltage, original_current = channel.voltage, channel.current
    selected = original_selection(hardware, bench_config)
    voltage, current = bench_config.channel_voltage(number), bench_config.current
    try:
        channel.voltage, channel.current = voltage, current
        assert channel.voltage == pytest.approx(voltage, abs=0.01)
        assert channel.current == pytest.approx(current, abs=0.01)
        select_channel(hardware, bench_config, number)
        for addressed in (number, None):
            hardware.set_voltage(voltage, channel=addressed)
            hardware.set_current(current, channel=addressed)
            assert hardware.get_voltage(addressed) == pytest.approx(voltage, abs=0.01)
            assert hardware.get_current(addressed) == pytest.approx(current, abs=0.01)
            hardware.set_apply(addressed, voltage, current)
            result = hardware.get_apply(addressed)
            assert isinstance(result, tuple)
            if addressed is None:
                assert result == pytest.approx((voltage, current), abs=0.01)
            else:
                assert len(result) == 4
                assert result[0] == f"CH{number}"
                assert result[2:] == pytest.approx((voltage, current), abs=0.01)
        for function, value in (("VOLT", voltage), ("CURR", current)):
            assert hardware.get_apply(number, function) == pytest.approx(
                value, abs=0.01
            )
        hardware.set_apply(number, voltage)
        assert channel.voltage == pytest.approx(voltage, abs=0.01)
    finally:
        channel.voltage, channel.current = original_voltage, original_current
        if selected is not None:
            hardware.selected_channel = selected


@pytest.mark.parametrize("protection", ["ocp", "ovp"])
def test_protection_settings_and_alarm_labels(
    hardware, channel, bench_config, protection
):
    value_name, enable_name = f"{protection}_value", f"{protection}_enabled"
    original_value, original_enabled = (
        getattr(channel, value_name),
        getattr(channel, enable_name),
    )
    selected = original_selection(hardware, bench_config)
    # Reuse the existing valid threshold instead of imposing model-specific ranges.
    try:
        select_channel(hardware, bench_config, channel.channel)
        setattr(channel, value_name, original_value)
        assert getattr(channel, value_name) == pytest.approx(original_value)
        for enabled in (True, False):
            setattr(channel, enable_name, enabled)
            assert getattr(channel, enable_name) is enabled
            for addressed in (channel.channel, None):
                getattr(hardware, f"set_{protection}_enable")(
                    enabled, channel=addressed
                )
                assert (
                    getattr(hardware, f"get_{protection}_enable")(addressed) is enabled
                )
                getattr(hardware, f"set_{protection}_value")(
                    original_value, channel=addressed
                )
                assert getattr(hardware, f"get_{protection}_value")(
                    addressed
                ) == pytest.approx(original_value)
        getattr(channel, f"clear_{protection}_label")()
        assert getattr(channel, f"{protection}_tripped") is False
        for addressed in (channel.channel, None):
            getattr(hardware, f"clear_{protection}_label")(channel=addressed)
            assert getattr(hardware, f"get_{protection}")(addressed) is False
    finally:
        setattr(channel, value_name, original_value)
        setattr(channel, enable_name, original_enabled)
        if selected is not None:
            hardware.selected_channel = selected


@pytest.mark.supported_on("remote_sense")
def test_remote_sensing(hardware, channel, bench_config):
    original = channel.sense_enabled
    selected = original_selection(hardware, bench_config)
    try:
        select_channel(hardware, bench_config, channel.channel)
        for enabled in (True, False):
            channel.sense_enabled = enabled
            assert channel.sense_enabled is enabled
            for addressed in (channel.channel, None):
                hardware.set_output_sense_enable(enabled, channel=addressed)
                assert hardware.get_output_sense_enable(addressed) is enabled
    finally:
        channel.sense_enabled = original
        if selected is not None:
            hardware.selected_channel = selected


def test_output_off_and_measurements(hardware, channel, bench_config):
    selected = original_selection(hardware, bench_config)
    try:
        select_channel(hardware, bench_config, channel.channel)
        channel.output_enabled = False
        assert channel.output_enabled is False
        assert channel.output_mode in {"CV", "CC", "UR"}
        for name in ("measured_voltage", "measured_current", "measured_power"):
            assert math.isfinite(getattr(channel, name))
        for function in (None, "VOLT", "CURR", "POWE", "ALL"):
            values = [
                channel.measure(function),
                hardware.measure(function),
                hardware.measure(function, channel.channel),
            ]
            for result in values:
                if function == "ALL":
                    assert isinstance(result, list) and len(result) == 3
                    assert all(math.isfinite(float(value)) for value in result)
                else:
                    assert isinstance(result, str) and math.isfinite(float(result))
        for addressed in (channel.channel, None):
            hardware.set_output_enable(False, channel=addressed)
            assert hardware.get_output_enable(addressed) is False
            assert hardware.get_output_mode(addressed) in {"CV", "CC", "UR"}
    finally:
        if selected is not None:
            hardware.selected_channel = selected


def test_output_on(hardware, channel, bench_config):
    if not bench_config.allow_output:
        pytest.skip("output activation requires --hardware-allow-output")
    voltage, current = channel.voltage, channel.current
    sense = original_sense(channel, bench_config)
    try:
        if sense is not None:
            channel.sense_enabled = False
        channel.voltage = bench_config.channel_voltage(channel.channel)
        channel.current = bench_config.current
        channel.output_enabled = True
        assert channel.output_enabled is True
        assert math.isfinite(channel.measured_voltage)
        assert math.isfinite(channel.measured_current)
        assert math.isfinite(channel.measured_power)
    finally:
        channel.output_enabled = False
        channel.voltage, channel.current = voltage, current
        if sense is not None:
            channel.sense_enabled = sense


@pytest.mark.parametrize("protection", ["ocp", "ovp"])
def test_protection_circuit_clear(
    hardware, channel, bench_config, pytestconfig, protection
):
    # The guide's source protection clear also turns the channel output on.
    if not pytestconfig.getoption("--hardware-guide"):
        pytest.skip("extended guide cases require --hardware-guide")
    if not bench_config.allow_output:
        pytest.skip("circuit clearing enables output; needs --hardware-allow-output")
    voltage, current = channel.voltage, channel.current
    sense = original_sense(channel, bench_config)
    try:
        if sense is not None:
            channel.sense_enabled = False
        channel.voltage = bench_config.channel_voltage(channel.channel)
        channel.current = bench_config.current
        getattr(hardware, f"clear_{protection}_circuit")(channel.channel)
        # Whether the output turns on without a prior trip is not documented.
        assert isinstance(channel.output_enabled, bool)
        assert getattr(channel, f"{protection}_tripped") is False
    finally:
        channel.output_enabled = False
        channel.voltage, channel.current = voltage, current
        if sense is not None:
            channel.sense_enabled = sense
