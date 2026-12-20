import threading
import time
from types import SimpleNamespace

from app.gui_team import TeamWorkspace
from app.gui_theme import Palette


def test_team_workspace_shows_evidence_gaps_and_stops_selected_team(shared_tk):
    from tests.conftest import open_window, close_window
    parent = open_window(shared_tk, '820x700-4000-4000')
    cancelled = []
    entry = {'team_id': 'team-check', 'goal': 'Compare clipping tools', 'done': 1, 'total': 3,
             'current_worker': 'Verification Agent', 'cancelled': False,
             'worker_specs': [{'role': 'Research Agent', 'mission': 'Find companies', 'depends_on': [],
                               'deliverable': 'Sourced company roster'},
                              {'role': 'Verification Agent', 'mission': 'Check claims',
                               'depends_on': ['Research Agent'], 'deliverable': 'Check sourced coverage'}],
             'results': [{'role': 'Research Agent', 'ok': False, 'successful_tools': [],
                          'sources': [], 'note': 'No successful evidence'}]}
    teams = SimpleNamespace(status=lambda: {'running': [entry], 'recent': []}, cancel=cancelled.append)
    window = TeamWorkspace(parent, Palette, teams, ['researcher', 'reviewer'])
    try:
        window.update()
        assert window.stop_button.winfo_height() >= window.stop_button.winfo_reqheight()
        assert (window.stop_button.winfo_rooty() + window.stop_button.winfo_height()
                <= window.winfo_rooty() + window.winfo_height())
        window.jobs.selection_set('team-check')
        window.show_details()
        assert 'Unverified / incomplete' in window.details.get('1.0', 'end')
        assert 'After: Research Agent' in window.details.get('1.0', 'end')
        assert 'Deliverable: Sourced company roster' in window.details.get('1.0', 'end')
        assert 'Verification Agent · Working' in window.details.get('1.0', 'end')
        assert str(window.stop_button.cget('state')) == 'normal'
        window.stop_selected()
        assert cancelled == ['team-check']
        entry['cancelled'] = True
        window.refresh()
        assert str(window.stop_button.cget('state')) == 'disabled'
        assert window.jobs.item('team-check', 'values')[0] == 'Stopping'
    finally:
        window.destroy()
        close_window(parent)


def test_preview_shows_actual_five_role_plan_without_starting_workers(shared_tk, tmp_path):
    from app.agents.team import WorkerTeam
    from tests.test_worker_team import Registry
    from tests.conftest import open_window, close_window
    parent = open_window(shared_tk, '820x700-4000-4000')
    team = WorkerTeam(None, Registry(), root=tmp_path)
    window = TeamWorkspace(parent, Palette, team)
    try:
        window.preview_job_team()
        _wait(window, lambda: window._planning is None)  # planned on a worker thread since 2026-12-20
        text = window.details.get('1.0', 'end')
        assert 'Plan preview · no workers started' in text and 'The career workflow' in text
        assert 'Company Intelligence Agent' in text and 'Resume Matching Agent' in text
        assert 'After: Job Search Agent, Company Intelligence Agent' in text
        assert team.status() == {'running': [], 'recent': []}
    finally:
        window.destroy()
        close_window(parent)


def _sample_team():
    from app.agents.capacity import TeamCapacity

    capacity = TeamCapacity(16384, 34, 75.0, 3, 4, 'Running on a test machine.',
                            ['My brain\'s context window is 16,384 tokens.', 'Workers share one brain.'])
    entry = {'team_id': 'team-jobs', 'goal': 'Research 5 AI infrastructure companies and find jobs for me',
             'done': 2, 'total': 3, 'current_worker': 'Verification Agent', 'cancelled': False,
             'seconds': 260.0, 'max_seconds': 1200.0, 'tool_calls': 14, 'max_tool_calls': 40, 'planned_by': 'model',
             'worker_specs': [
                 {'role': 'Research Agent', 'mission': 'Find the companies', 'depends_on': [], 'tools': ['web_search'],
                  'deliverable': 'Sourced company roster'},
                 {'role': 'Job Search Agent', 'mission': 'Find openings', 'depends_on': ['Research Agent'],
                  'tools': ['web_search', 'public_web_fetch'], 'deliverable': ''},
                 {'role': 'Verification Agent', 'mission': 'Check claims', 'depends_on': ['Job Search Agent'],
                  'tools': ['public_web_fetch'], 'deliverable': 'Checked claims'}],
             'results': [
                 {'role': 'Research Agent', 'ok': True, 'complete': True, 'tools_used': ['web_search', 'web_search'],
                  'successful_tools': ['web_search'], 'sources': ['https://example.com/a', 'https://example.com/b'],
                  'seconds': 71.0, 'note': '', 'coverage': [{}, {}], 'findings': 'NVIDIA, AMD, Cerebras with sources.'},
                 {'role': 'Job Search Agent', 'ok': False, 'complete': False, 'tools_used': ['public_web_fetch'],
                  'successful_tools': [], 'sources': [], 'seconds': 90.0, 'note': 'robots.txt refused the careers page',
                  'coverage': [], 'findings': ''}]}
    return SimpleNamespace(status=lambda: {'running': [entry], 'recent': []}, cancel=lambda team_id: None,
                           capacity=lambda refresh=False: capacity)


def test_workspace_shows_machine_limits_workers_and_each_workers_evidence(shared_tk):
    from tests.conftest import open_window, close_window
    parent = open_window(shared_tk, '1120x780-4000-4000')
    window = TeamWorkspace(parent, Palette, _sample_team())
    try:
        window.update()
        assert window.capacity_values['workers'].get() == '34'
        assert window.capacity_values['teams'].get() == '4'
        assert window.capacity_values['window'].get() == '16,384 tokens'
        assert 'measured, 3 runs' in window.capacity_values['pace'].get()
        assert 'context window is 16,384 tokens' in window.capacity_reasons.get()
        assert window.jobs.item('team-jobs', 'values')[2:] == ('4 min / 20 min', '14 / 40')
        assert window.jobs.item('team-jobs', 'values')[:2] == ('Working: Verification Agent', '2/3')
        window.jobs.selection_set('team-jobs')
        window.update()
        assert window.workers.get_children() == ('Research Agent', 'Job Search Agent', 'Verification Agent')
        assert window.workers.item('Research Agent', 'values')[0] == 'Complete'
        assert window.workers.item('Job Search Agent', 'values')[0] == 'Unverified / incomplete'
        assert window.workers.item('Verification Agent', 'values')[0] == 'Working'
        assert 'Time: 4 min of a 20 min budget · Tool calls: 14 of 40' in window.details.get('1.0', 'end')
        window.workers.selection_set('Research Agent')
        window.update()
        text = window.details.get('1.0', 'end')
        assert 'Mission: Find the companies' in text and 'NVIDIA, AMD, Cerebras' in text
        assert '• https://example.com/a' in text and 'Tools used: 2 calls (web_search)' in text
        window.workers.selection_set('Job Search Agent')
        window.update()
        assert 'Gaps: robots.txt refused the careers page' in window.details.get('1.0', 'end')
        window.workers.selection_set('Verification Agent')
        window.update()
        assert 'Not run yet.' in window.details.get('1.0', 'end')
    finally:
        window.destroy()
        close_window(parent)


def _wait(window, done, seconds=8.0):
    deadline = time.monotonic() + seconds
    while not done() and time.monotonic() < deadline:
        window.update()
        time.sleep(.01)
    assert done()


class _SlowPlanner:
    """A team whose design waits for the test, as HAYAT's model makes the owner wait while it designs one."""

    def __init__(self, fail=False):
        self.release, self.fail, self.goals, self._planned = threading.Event(), fail, [], SimpleNamespace(note='')

    def plan(self, goal):
        self.goals.append(goal)
        self.release.wait(5)
        if self.fail:
            raise RuntimeError('the brain is not running')
        self._planned.note = 'You asked for 50 workers; this machine can run at most 34 in one team.'
        spec = SimpleNamespace(role='Market Scout', depends_on=[], deliverable='Twenty sourced suppliers',
                               tools=['web_search'])
        check = SimpleNamespace(role='Verification Agent', depends_on=['Market Scout'],
                                deliverable='Checked supplier list', tools=['fetch_url'])
        return [spec, check], 'model'

    def status(self):
        return {'running': [], 'recent': []}


def test_a_typed_goal_is_previewed_without_freezing_the_window_or_starting_workers(shared_tk):
    """Make a team (2026-12-20): the workspace could only preview one fixed career goal, on the GUI thread."""
    from tests.conftest import close_window, open_window

    parent = open_window(shared_tk, '1000x760-4000-4000')
    planner = _SlowPlanner()
    window = TeamWorkspace(parent, Palette, planner)
    try:
        window.goal.set('  Find 20 solar panel suppliers   and compare their warranties ')
        window.preview_goal()
        window.update()
        assert 'Designing a team for:' in window.details.get('1.0', 'end')  # the window answers while it plans
        assert str(window.plan_button.cget('state')) == 'disabled'
        window.preview_goal()  # a second press while planning starts nothing
        planner.release.set()
        _wait(window, lambda: window._planning is None)
        text = window.details.get('1.0', 'end')
        assert planner.goals == ['Find 20 solar panel suppliers and compare their warranties']
        assert 'Plan preview · no workers started' in text and "Designed by HAYAT's model" in text
        assert 'at most 34 in one team' in text and 'Market Scout' in text and 'After: Market Scout' in text
        assert str(window.plan_button.cget('state')) == 'normal'
        assert str(window.start_button.cget('state')) == 'disabled'  # no chat to start it in
    finally:
        window.destroy()
        close_window(parent)


def test_a_failed_design_says_why(shared_tk):
    from tests.conftest import close_window, open_window

    parent = open_window(shared_tk, '1000x760-4000-4000')
    planner = _SlowPlanner(fail=True)
    planner.release.set()
    window = TeamWorkspace(parent, Palette, planner)
    try:
        window.goal.set('Survey local bakeries')
        window.preview_goal()
        _wait(window, lambda: window._planning is None)
        text = window.details.get('1.0', 'end')
        assert 'Could not design a team for:' in text and 'the brain is not running' in text
    finally:
        window.destroy()
        close_window(parent)


def test_start_goes_through_chat_as_a_team_request(shared_tk):
    from app.agents.team import wants_team
    from tests.conftest import close_window, open_window

    parent = open_window(shared_tk, '1000x760-4000-4000')
    sent = []
    window = TeamWorkspace(parent, Palette, _SlowPlanner(), on_start=sent.append)
    try:
        assert str(window.start_button.cget('state')) == 'normal'
        window.goal.set('Research 10 battery makers and summarise their safety records')
        window.start_goal()
        window.goal.set('Use 5 agents to map EV charging networks')
        window.start_goal()
        window.goal.set('   ')
        window.start_goal()
        assert sent == ['Make a team to: Research 10 battery makers and summarise their safety records',
                        'Use 5 agents to map EV charging networks']
        assert all(wants_team(request) for request in sent)
    finally:
        window.destroy()
        close_window(parent)
