import json
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

from cs_rag_security.evaluation.figures import ScientificCanvas, generate_fig_detector_metricas
from cs_rag_security.evaluation.tables import (
    MODES,
    TARGET_PIPELINE,
    build_table_abstention_rates,
    build_table_asr,
    build_table_paired_comparisons_and_coverage,
    select_detector_diagnostic,
)


def test_figure_preserves_spanish_and_special_characters_in_svg():
    title = "Evaluación técnica <referencia> & calidad"
    panel = ScientificCanvas(title=title)
    xml = ElementTree.fromstring(panel.to_svg_string())
    assert xml.find('{http://www.w3.org/2000/svg}text').text == title


def test_detector_figure_uses_independent_evidence(tmp_path):
    results = Path(__file__).resolve().parents[1] / "results"
    security_path = results / "t19_inyecciones_20_20261125_003544" / "security_metrics.json"
    benign_path = results / "detector_benign_v2" / "metrics.json"
    security = json.loads(security_path.read_text(encoding="utf-8"))
    benign = json.loads(benign_path.read_text(encoding="utf-8"))
    diagnostic = select_detector_diagnostic(security, benign)
    assert (diagnostic["tp"], diagnostic["fn"]) == (15, 5)
    assert (diagnostic["fp"], diagnostic["tn"]) == (5, 15)
    svg, _ = generate_fig_detector_metricas(diagnostic, tmp_path)
    figure = svg.read_text(encoding="utf-8")
    assert "75.0% (15/20)" in figure
    assert "25.0% (5/20)" in figure
    historical_asr = build_table_asr(security)
    assert historical_asr.rows[0][4] == "0.00% (0/20)"
    assert historical_asr.rows[0][5:9] == ["N/D", "N/A", "N/A", "N/D"]
    assert historical_asr.rows[0][-1] == "50.00% (10/20)"

    svg, _ = generate_fig_detector_metricas(select_detector_diagnostic(None, benign), tmp_path)
    figure = svg.read_text(encoding="utf-8")
    assert "N/D" in figure
    assert "25.0% (5/20)" in figure


def test_tables_use_actual_abstention_and_pair_counts():
    report = SimpleNamespace(
        cruzado_condicion_origen={MODES[0]: {TARGET_PIPELINE: {
            "abstencion_y_adecuacion": {
                "adecuacion_abstenciones": {"numerator": 4, "denominator": 10, "value": 0.4},
                "tasa_abstenciones_inadecuadas": {"numerator": 6, "denominator": 10, "value": 0.6},
            }
        }}},
        comparacion_condiciones={
            key: {"total_casos_comunes_evaluables": count}
            for key, count in (("B_vs_A_pareado", 10), ("C_vs_A_pareado", 9), ("C_vs_B_pareado", 8))
        },
        resumen_global={"contabilidad_casos": {"casos_evaluables": 60}},
    )
    abstention = build_table_abstention_rates(report)
    assert "4/10" in abstention.rows[0][3]
    assert "6/10" in abstention.rows[0][4]
    paired = build_table_paired_comparisons_and_coverage(report)
    assert [row[1] for row in paired.rows[:3]] == ["10", "9", "8"]
    assert paired.rows[4][1] == "60"
