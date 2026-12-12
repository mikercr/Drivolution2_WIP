"""Contract checks without a running FIWARE stack."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path("agent").resolve()))
import drivolution_workstation_agent as agent


class AgentTest(unittest.TestCase):
    @patch('requests.post')
    def test_provision_and_emit(self, post):
        agent.provision([1, 2, 3])
        self.assertEqual(post.call_count, 5)
        sub = post.call_args.kwargs['json']
        self.assertEqual(sub['watchedAttributes'], ['eventId'])
        self.assertEqual(sub['entities'], [{'type':'Workstation'}])
        for station in [1,2,3]:
            dev = post.call_args_list[station].kwargs['json']['devices'][0]
            self.assertEqual(dev['device_id'], f'ws-{station}')
            self.assertEqual([a['name'] for a in dev['attributes']], sub['notification']['attributes'])
            start = agent.event(station, 20, 'operation', 'ProcessingStarted')
            end = agent.event(station, 20, 'operation', 'ProcessingCompleted')
            self.assertNotEqual(start['eventId'],end['eventId'])
            for payload in [start, end]:
                agent.send(payload)
                self.assertEqual(post.call_args.kwargs['params']['i'],dev['device_id'])
                self.assertEqual(set(post.call_args.kwargs['json']),set(agent.FIELDS))


if __name__ == '__main__':
    unittest.main()
