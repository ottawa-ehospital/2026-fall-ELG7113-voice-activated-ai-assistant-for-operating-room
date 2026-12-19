def test_patient_resource(client):
    p = client.get("/api/fhir/Patient/pt-001").json()
    assert p["resourceType"] == "Patient" and p["name"][0]["family"] == "Whitaker"


def test_unknown_patient_404(client):
    assert client.get("/api/fhir/Patient/nope").status_code == 404


def test_blood_pressure_observation_has_components(client):
    b = client.get("/api/fhir/Observation", params={"patient": "pt-001", "code": "85354-9", "_count": 1}).json()
    obs = b["entry"][0]["resource"]
    systolic, diastolic = obs["component"]
    assert (systolic["valueQuantity"]["value"], diastolic["valueQuantity"]["value"]) == (118, 74)
    assert obs["code"]["coding"][0]["system"] == "http://loinc.org"


def test_category_filter_and_flag(client):
    b = client.get("/api/fhir/Observation", params={"patient": "pt-001", "category": "laboratory"}).json()
    assert b["total"] == 7
    hb = next(e["resource"] for e in b["entry"] if e["resource"]["code"]["coding"][0]["code"] == "718-7")
    assert hb["interpretation"][0]["coding"][0]["code"] == "L"


def test_imaging_and_procedure_bundles(client):
    studies = client.get("/api/fhir/ImagingStudy", params={"patient": "pt-001"}).json()
    assert studies["total"] == 3 and studies["entry"][0]["resource"]["modality"][0]["code"] in {"CT", "DX"}
    proc = client.get("/api/fhir/Procedure", params={"patient": "pt-001"}).json()["entry"][0]["resource"]
    assert proc["status"] == "in-progress"
