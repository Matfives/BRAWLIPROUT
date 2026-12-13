import pytest

from app.proxy_network import validate_proxy_network

SUBNET = "172.31.240.0/28"
IP_RANGE = "172.31.240.8/29"
CADDY_IP = "172.31.240.2"


@pytest.mark.parametrize(("subnet", "ip_range", "caddy"), [
    (SUBNET, IP_RANGE, CADDY_IP),
    ("172.30.246.32/27", "172.30.246.48/28", "172.30.246.39"),
])
def test_proxy_network_accepts_separate_static_and_dynamic_addresses(subnet, ip_range, caddy):
    validate_proxy_network(subnet, ip_range, caddy)


@pytest.mark.parametrize(("subnet", "ip_range", "caddy", "error"), [
    (SUBNET, IP_RANGE, "*", "une seule adresse IPv4"),
    (SUBNET, IP_RANGE, "172.31.240.2,172.31.240.3", "une seule adresse IPv4"),
    (SUBNET, IP_RANGE, "172.31.240.9", "en dehors de BRAWL_PROXY_IP_RANGE"),
    (SUBNET, IP_RANGE, "172.31.240.1", "distincte de la passerelle"),
    (SUBNET, IP_RANGE, "172.31.240.15", "adresse hôte libre"),
    (SUBNET, IP_RANGE, "172.31.241.2", "adresse hôte libre"),
    (SUBNET, "172.31.240.0/31", CADDY_IP, "une adresse utilisable"),
    (SUBNET, "172.31.241.8/29", CADDY_IP, "incluse dans BRAWL_PROXY_SUBNET"),
    (SUBNET, "172.31.240.9/29", CADDY_IP, "notation CIDR"),
])
def test_proxy_network_rejects_an_unsafe_or_inconsistent_plan(subnet, ip_range, caddy, error):
    with pytest.raises(ValueError, match=error):
        validate_proxy_network(subnet, ip_range, caddy)


def test_app_refuses_to_start_with_caddy_inside_the_dynamic_range(client_factory, monkeypatch):
    monkeypatch.setenv("BRAWL_PROXY_SUBNET", SUBNET)
    monkeypatch.setenv("BRAWL_PROXY_IP_RANGE", IP_RANGE)
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "172.31.240.10")
    client, requests = client_factory()
    with pytest.raises(ValueError, match="en dehors de BRAWL_PROXY_IP_RANGE"):
        with client:
            pytest.fail("L’application a démarré avec une adresse de proxy dans la plage dynamique.")
    assert not requests
