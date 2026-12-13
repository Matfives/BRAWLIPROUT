"""Vérifie le plan IPv4 du réseau Compose de production."""

import argparse
import os
from ipaddress import IPv4Address, IPv4Network


def _read_cidr(value: str, name: str) -> IPv4Network:
    try:
        network = IPv4Network(value)
    except ValueError:
        raise ValueError(f"{name} doit être un réseau IPv4 en notation CIDR.") from None
    if str(network) != value:
        raise ValueError(f"{name} doit être un réseau IPv4 en notation CIDR.")
    return network


def validate_proxy_network(subnet: str, ip_range: str, caddy_ip: str) -> None:
    network = _read_cidr(subnet, "BRAWL_PROXY_SUBNET")
    pool = _read_cidr(ip_range, "BRAWL_PROXY_IP_RANGE")
    try:
        proxy = IPv4Address(caddy_ip)
    except ValueError:
        raise ValueError("BRAWL_CADDY_IP doit contenir une seule adresse IPv4.") from None

    if not pool.subnet_of(network):
        raise ValueError("BRAWL_PROXY_IP_RANGE doit être incluse dans BRAWL_PROXY_SUBNET.")
    # Docker réserve la première adresse hôte du bridge à sa passerelle par défaut.
    first_container_ip = int(network.network_address) + 2
    last_container_ip = int(network.broadcast_address) - 1
    if not first_container_ip <= int(proxy) <= last_container_ip:
        raise ValueError("BRAWL_CADDY_IP doit être une adresse hôte libre du sous-réseau, distincte de la passerelle.")
    if proxy in pool:
        raise ValueError("BRAWL_CADDY_IP doit être en dehors de BRAWL_PROXY_IP_RANGE.")
    if max(first_container_ip, int(pool.network_address)) > min(last_container_ip, int(pool.broadcast_address)):
        raise ValueError("BRAWL_PROXY_IP_RANGE doit contenir une adresse utilisable par un conteneur.")


def validate_configured_proxy_network() -> None:
    subnet = os.environ.get("BRAWL_PROXY_SUBNET")
    ip_range = os.environ.get("BRAWL_PROXY_IP_RANGE")
    if subnet is not None or ip_range is not None:
        validate_proxy_network(subnet or "", ip_range or "", os.environ.get("FORWARDED_ALLOW_IPS", ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("subnet", metavar="SOUS_RESEAU")
    parser.add_argument("ip_range", metavar="PLAGE_DYNAMIQUE")
    parser.add_argument("caddy_ip", metavar="IP_CADDY")
    args = parser.parse_args()
    try:
        validate_proxy_network(args.subnet, args.ip_range, args.caddy_ip)
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    print("Plan réseau Compose valide.")


if __name__ == "__main__":
    main()
