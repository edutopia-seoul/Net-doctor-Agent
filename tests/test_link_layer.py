from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from netdoctor.collectors import link_layer as link


class LinkSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.base = self.root / 'eth9'
        (self.base / 'statistics').mkdir(parents=True)
        self.boot = self.root / 'boot-id'
        self.boot.write_text('9fa721ca-e6ab-40ae-a290-496a5d199a71\n')
        for field, value in {'ifindex':'7','type':'1','carrier':'1','operstate':'up',
                             'speed':'100','duplex':'full','carrier_changes':'2'}.items():
            (self.base / field).write_text(value+'\n')
        for name in link.COUNTERS:
            (self.base / 'statistics' / name).write_text('0\n')

    def sample(self):
        return link.snapshot('eth9', sysfs=self.root, boot_id=self.boot)

    def test_ethernet_reads_real_values_and_utc_identity(self):
        sample = self.sample()
        self.assertEqual((sample.kind,sample.carrier,sample.operstate,sample.speed_mbps,sample.duplex),
                         ('ethernet',True,'up',100,'full'))
        self.assertEqual(sample.identity.ifindex,7)
        self.assertTrue(sample.stable)
        self.assertTrue(sample.sampled_at.endswith('+00:00'))
        self.assertTrue(all(v==0 for v in sample.counters.values()))

    def test_interface_selected_from_network_without_hardcoded_name(self):
        with patch.object(link, 'snapshot', return_value='sample') as sample:
            self.assertEqual(link.snapshot_network({'default_interface':'custom0'}),'sample')
        sample.assert_called_once_with('custom0')

    def test_missing_carrier_does_not_become_false(self):
        (self.base/'carrier').unlink()
        sample=self.sample()
        self.assertIsNone(sample.carrier)
        self.assertIn('carrier',sample.unavailable)

    def test_zero_carrier_is_measured_false(self):
        (self.base/'carrier').write_text('0\n')
        self.assertIs(self.sample().carrier,False)

    def test_unknown_duplex_is_null(self):
        (self.base/'duplex').write_text('unknown\n')
        self.assertIsNone(self.sample().duplex)

    def test_unknown_speed_is_not_zero(self):
        for text in ('-1','0','Unknown!'):
            with self.subTest(text=text):
                (self.base/'speed').write_text(text+'\n')
                self.assertIsNone(self.sample().speed_mbps)

    def test_wifi_retains_generic_counters_without_inventing_ethernet_fields(self):
        (self.base/'wireless').mkdir()
        (self.base/'speed').unlink();(self.base/'duplex').unlink()
        sample=self.sample()
        self.assertEqual(sample.kind,'wifi')
        self.assertIsNone(sample.speed_mbps)
        self.assertIsNone(sample.duplex)
        self.assertEqual(sample.counters['rx_errors'],0)

    def test_unsupported_interface_keeps_unmeasured_values_null(self):
        sample=link.snapshot('missing0',sysfs=self.root,boot_id=self.boot)
        self.assertFalse(sample.stable)
        self.assertIsNone(sample.carrier)
        self.assertTrue(all(v is None for v in sample.counters.values()))

    def test_missing_counter_is_distinct_from_zero(self):
        (self.base/'statistics/rx_errors').unlink()
        sample=self.sample()
        self.assertIsNone(sample.counters['rx_errors'])
        self.assertEqual(sample.counters['tx_errors'],0)

    def test_malformed_counter_is_not_coerced(self):
        for text in ('-1','1.5','garbage'):
            with self.subTest(text=text):
                (self.base/'statistics/rx_packets').write_text(text)
                self.assertIsNone(self.sample().counters['rx_packets'])

    def test_interface_path_traversal_is_rejected_before_reading(self):
        for name in ('../enp1s0','/sys/class/net/enp1s0','..','-s','a'*16,None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                link.snapshot(name,sysfs=self.root,boot_id=self.boot)

    def test_recreation_during_snapshot_is_marked_unstable(self):
        sample=self.sample()
        changed=replace(sample.identity,ifindex=8)
        with patch.object(link,'_identity',side_effect=[sample.identity,changed]):
            self.assertFalse(self.sample().stable)


class CounterIntervalTests(unittest.TestCase):
    def setUp(self):
        identity=link.Identity('eth9',7,'/sys/devices/pci/net/eth9',123,'boot-a')
        self.before=link.Snapshot(identity,True,'2026-11-30T00:00:00+00:00',100.,'ethernet',
                                  True,'up',100,'full',{name:0 for name in link.COUNTERS},2,())
        self.after=replace(self.before,monotonic_seconds=110.)

    def test_measured_zero_is_a_valid_delta(self):
        result=link.calculate_interval(self.before,self.after)
        self.assertTrue(result.complete)
        self.assertEqual(result.duration_seconds,10.)
        self.assertTrue(all(v==0 for v in result.deltas.values()))

    def test_counter_increase_uses_after_minus_before(self):
        before=replace(self.before,counters={name:100 for name in link.COUNTERS})
        after=replace(self.after,counters={name:130 for name in link.COUNTERS})
        self.assertEqual(link.calculate_interval(before,after).deltas,{name:30 for name in link.COUNTERS})

    def test_any_counter_decrease_invalidates_whole_reset_interval(self):
        before=replace(self.before,counters={name:100 for name in link.COUNTERS})
        after=replace(self.after,counters={name:130 for name in link.COUNTERS})
        after=replace(after,counters={**after.counters,'rx_errors':0})
        result=link.calculate_interval(before,after)
        self.assertTrue(all(v is None for v in result.deltas.values()))
        self.assertIn('counter_decreased:rx_errors',result.invalid_reasons)

    def test_interface_name_index_inode_boot_or_path_change_invalidates(self):
        for field,value in [('name','eth10'),('ifindex',8),('inode',124),('boot_id','boot-b'),
                            ('device_path','/sys/devices/new/net/eth9')]:
            with self.subTest(field=field):
                after=replace(self.after,identity=replace(self.after.identity,**{field:value}))
                self.assertTrue(all(v is None for v in link.calculate_interval(self.before,after).deltas.values()))

    def test_carrier_counter_decrease_is_a_reset_indicator(self):
        result=link.calculate_interval(self.before,replace(self.after,carrier_changes=0))
        self.assertIn('carrier_counter_decreased',result.invalid_reasons)
        self.assertFalse(result.complete)

    def test_missing_counter_only_omits_that_delta(self):
        for missing in (None,True,-1):
            with self.subTest(missing=missing):
                after=replace(self.after,counters={**self.after.counters,'rx_errors':missing})
                result=link.calculate_interval(self.before,after)
                self.assertIsNone(result.deltas['rx_errors'])
                self.assertEqual(result.deltas['tx_errors'],0)

    def test_missing_identity_invalidates_all_deltas(self):
        after=replace(self.after,identity=replace(self.after.identity,ifindex=None),stable=False)
        self.assertTrue(all(v is None for v in link.calculate_interval(self.before,after).deltas.values()))

    def test_bad_monotonic_interval_is_never_reported_valid(self):
        for clock in (100.,99.,float('nan'),float('inf'),-1.,True,None):
            with self.subTest(clock=clock):
                result=link.calculate_interval(self.before,replace(self.after,monotonic_seconds=clock))
                self.assertIsNone(result.duration_seconds)
                self.assertTrue(all(v is None for v in result.deltas.values()))

    def test_wall_clock_does_not_replace_monotonic_elapsed(self):
        after=replace(self.after,sampled_at='2026-11-29T00:00:00+00:00')
        self.assertEqual(link.calculate_interval(self.before,after).duration_seconds,10.)


if __name__=='__main__':
    unittest.main()
