def test_rail_in_spec(verify) -> None:
    # limit lives in sequences/rail.yaml; verify resolves it from the step
    verify("rail_voltage", 3.28)
