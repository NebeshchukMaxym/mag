"""No-Django regression tests for Stage 5 sensitivity and snapshot immutability."""
import copy
import math
import unittest

from assessment.decision_methods import DecisionError, topsis, vikor
from assessment.sensitivity_service import (
    normalize_weights, prepare_snapshot, read_scenario_input,
    reweight_one, scenario, sweep,
)


MATRIX = [[82, 75, 30], [74, 90, 35], [88, 70, 28]]
DIRECTIONS = ['benefit', 'benefit', 'cost']
WEIGHTS = [0.5, 0.3, 0.2]


def fixture():
    t = topsis(MATRIX, WEIGHTS, DIRECTIONS)
    k = vikor(MATRIX, WEIGHTS, DIRECTIONS, 0.5)
    src = {
        'criteria': [{'name': 'Знання', 'direction': 'benefit'},
                     {'name': 'Навички', 'direction': 'benefit'},
                     {'name': 'Час', 'direction': 'cost'}],
        'students': [{'name': name, 'scores': list(scores)}
                     for name, scores in zip(['A', 'Б', 'В'], MATRIX)],
        'v': 0.5,
    }
    result = {
        'weights': [{'name': s, 'value': w}
                    for s, w in zip(['Знання', 'Навички', 'Час'], WEIGHTS)],
        'students': [{'name': name, 'topsis_rank': t.ranks[i], 'vikor_rank': k.ranks[i]}
                     for i, name in enumerate(['A', 'Б', 'В'])],
        'vikor': {'v': 0.5},
    }
    return src, result


class Stage5SensitivityTest(unittest.TestCase):
    def setUp(self):
        self.source, self.result = fixture()
        self.prepared = prepare_snapshot(self.source, self.result)

    def test_baseline_matches_control_example(self):
        s = scenario(self.prepared, WEIGHTS, .5)
        self.assertEqual([x['topsis_rank'] for x in s['rows']], [2,3,1])
        self.assertEqual([x['vikor_rank'] for x in s['rows']], [2,3,1])
        self.assertAlmostEqual(s['rows'][2]['topsis'], .5600, places=3)
        self.assertAlmostEqual(s['rows'][2]['vikor_q'], .1364, places=3)
        self.assertEqual(s['changed_topsis'], 0)
        self.assertEqual(s['changed_vikor'], 0)

    def test_scenario_changes_when_weights_change(self):
        changed = scenario(self.prepared, [.1,.8,.1], .5)
        self.assertEqual(sum(changed['weights']), 1.0)
        self.assertGreater(changed['changed_topsis'] + changed['changed_vikor'], 0)

    def test_rescaling_preserves_other_relative_weights(self):
        new = reweight_one(WEIGHTS, 0, .6)
        self.assertAlmostEqual(new[0], .6)
        self.assertAlmostEqual(new[1] / new[2], .3/.2)
        self.assertAlmostEqual(sum(new), 1.0)

    def test_endpoint_single_weight_handles_zero_other_weights(self):
        w = reweight_one([1,0,0], 0, 0)
        self.assertEqual(w, [0., .5, .5])
        scen = scenario(self.prepared, [0, 0, 1], .5)
        self.assertTrue(all(1 <= row['topsis_rank'] <= 3 for row in scen['rows']))

    def test_sweep_has_21_steps_and_distinct_leader_scenarios(self):
        result = sweep(self.prepared, WEIGHTS, 0, .5)
        self.assertEqual(len(result['points']), 21)
        self.assertEqual([p['percent'] for p in result['samples']], [0,25,50,75,100])
        self.assertEqual(result['points'][0]['weights'][0], 0)
        self.assertEqual(result['points'][-1]['weights'][0], 1)
        self.assertTrue(all(1 <= rank <= 3 for point in result['points'] for rank in point['topsis_ranks']))
        self.assertTrue(result['topsis_transitions'] or result['vikor_transitions'])

    def test_frozen_source_and_result_are_not_mutated(self):
        original_source, original_result = copy.deepcopy(self.source), copy.deepcopy(self.result)
        scenario(self.prepared, [.2,.5,.3], .75)
        sweep(self.prepared, [.2,.5,.3], 1, .75)
        self.assertEqual(self.source, original_source)
        self.assertEqual(self.result, original_result)

    def test_invalid_weight_inputs_rejected(self):
        for weights in ([0,0,0], [math.nan,.4,.6], [-.1,.5,.6], [0.2,0.8]):
            with self.subTest(weights=weights), self.assertRaises(DecisionError):
                normalize_weights(weights, 3)

    def test_invalid_form_sum_rejected(self):
        with self.assertRaises(DecisionError):
            read_scenario_input({'w_0':'50','w_1':'30','w_2':'10','criterion':'0','v':'0.5'}, self.prepared)

    def test_form_parsing_allows_comma_decimal(self):
        w,v,i = read_scenario_input({'w_0':'50,0','w_1':'30,0','w_2':'20,0','criterion':'2','v':'0,75'}, self.prepared)
        self.assertEqual((v, i), (.75, 2))
        self.assertEqual(w, WEIGHTS)

    def test_invalid_v_or_criterion_rejected(self):
        with self.assertRaises(DecisionError):
            read_scenario_input({'criterion':'50','v':'0.5'}, self.prepared, expect_scenario=False)
        with self.assertRaises(DecisionError):
            read_scenario_input({'criterion':'0','v':'1.3'}, self.prepared, expect_scenario=False)

    def test_sweep_cost_direction_matters(self):
        saved = copy.deepcopy(self.source)
        self.source['criteria'][2]['direction'] = 'benefit'
        new = prepare_snapshot(self.source, self.result)
        self.assertNotEqual(scenario(new,WEIGHTS,.5)['rows'][0]['topsis'], scenario(self.prepared,WEIGHTS,.5)['rows'][0]['topsis'])
        self.source = saved


if __name__ == '__main__':
    unittest.main()
