#!/usr/bin/env python3
"""Offline USD infrastructure comparison; never a Solid Cloud bill or deployment."""
import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def quantity(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError('A finite non-negative quantity is required') from None
    if not number.is_finite() or number < 0:
        raise ValueError('A finite non-negative quantity is required')
    return number


def estimate(prices, *, compute_hours='730', storage_hours='730',
             ipv4_hours='730', month_hours='730', egress_gb='50',
             free_egress_gb='100', app_size='small', surplus_vcpu_hours='0'):
    compute, storage, ipv4, month, egress, free, surplus = map(quantity, (
        compute_hours, storage_hours, ipv4_hours, month_hours, egress_gb,
        free_egress_gb, surplus_vcpu_hours))
    if month == 0 or storage > month:
        raise ValueError('Storage must fit a positive modeled month')
    if free > 100 or egress > 10240:
        raise ValueError('This model supports at most 100 free GB and 10,240 total GB')
    if app_size not in {'small', 'medium'}:
        raise ValueError('App size must be small or medium')
    rates = {key: quantity(value['usd_per_unit']) for key, value in prices['rates'].items()}
    instances = {'web-01': 't3.small', 'app-01': 't3.'+app_size,
                 'app-02': 't3.'+app_size, 'db-01': 'c6i.large'}
    compute_lines = {role: rates[kind]*compute for role, kind in instances.items()}
    items = dict(compute=sum(compute_lines.values()),
                 root_storage=rates['gp3']*80*storage/month,
                 public_ipv4=rates['ipv4']*ipv4,
                 internet_egress=rates['egress_first_tier']*max(Decimal(0), egress-free),
                 t3_surplus_cpu=rates['t3_surplus_cpu']*surplus)
    total = sum(items.values())
    money = lambda value: str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    return dict(
        comparison_only=True, solid_actual_bill_usd=None,
        currency='USD', region='ap-northeast-2',
        assumptions=dict(compute_hours=str(compute), storage_hours=str(storage),
                         ipv4_hours=str(ipv4), month_hours=str(month),
                         egress_billing_gb=str(egress), allocated_free_egress_gb=str(free),
                         public_ipv4_count=1, root_storage_gb=80,
                         t3_billable_surplus_vcpu_hours=str(surplus),
                         app_size=app_size, tax_included=False,
                         local_backup_already_inside_root_storage=True),
        instances=instances,
        per_vm_compute_usd={role:money(value) for role,value in compute_lines.items()},
        line_items_usd={key:money(value) for key,value in items.items()},
        unrounded_line_items_usd={key:str(value) for key,value in items.items()},
        subtotal_usd=money(total), unrounded_subtotal_usd=str(total),
        per_assumed_monthly_user_usd={str(n):money(total/n) for n in (1,10,100)},
        excluded=['VAT/taxes and FX', 'automated off-host backup and storage',
                  'NAT/VPN/ALB/managed database', 'DNS/domain/TLS operations',
                  'cross-AZ traffic, extra IOPS and paid monitoring',
                  'developer labor and existing Mac costs'],
        limits=['No performance equivalence between Solid and AWS',
                '730 hours is a comparison convention, not a monthly billing calendar',
                'Egress and surplus credits are assumptions, not measured consumption',
                'No AWS resources were deployed'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option, default in [('compute-hours','730'), ('storage-hours','730'),
                            ('ipv4-hours','730'), ('month-hours','730'),
                            ('egress-gb','50'), ('free-egress-gb','100'),
                            ('surplus-vcpu-hours','0')]:
        parser.add_argument('--'+option, default=default)
    parser.add_argument('--app-size', choices=['small','medium'], default='small')
    args = vars(parser.parse_args())
    prices = json.loads((ROOT/'evidence/cost/aws-prices.json').read_text())
    try:
        result = estimate(prices, **args)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
