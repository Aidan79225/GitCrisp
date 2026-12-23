from git_gui.domain.entities import ConflictForecast, ConflictKind, ForecastFile


def test_a_forecast_without_files_has_no_conflicts():
    assert not ConflictForecast().has_conflicts
    assert ConflictForecast((ForecastFile("a", ConflictKind.BINARY),)).has_conflicts
