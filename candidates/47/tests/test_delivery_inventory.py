import unittest
from copy import deepcopy


SOURCES = ('components', 'required_dependencies')
EXCLUSIONS = (
    ('R-140', 'billing'),
    ('R-141', 'tariffs'),
    ('R-142', 'roi'),
    ('R-143', 'advanced_rbac'),
    ('R-144', 'multitenancy'),
    ('R-145', '1c'),
    ('R-146', 'messengers'),
    ('R-147', 'industrial_qa_scoring'),
    ('R-148', 'visual_bpmn_editor'),
    ('M-02', 'duration_forecast'),
    ('M-02', 'autoscaling'),
    ('M-02', 'plugin_skill_library'),
    ('M-02', 'multiple_campaign_managers'),
    ('M-02', 'advanced_org_permissions'),
)


class DeliveryInventoryTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.delivery_inventory import validate_inventory
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.delivery_inventory':
                raise
            self.fail('Отсутствует модуль agrobot/delivery_inventory.py')
        self.validate = validate_inventory

    def check_result(self, manifest, expected):
        before = deepcopy(manifest)
        result = self.validate(manifest)
        self.assertEqual(manifest, before)
        self.assertEqual(result, expected)

    def check_invalid(self, manifest):
        before = deepcopy(manifest)
        with self.assertRaises(ValueError):
            self.validate(manifest)
        self.assertEqual(manifest, before)

    def test_allowed_inventory(self):
        for components, dependencies in ((['core', 'ui'], ['sqlite']), ([], [])):
            with self.subTest(components=components):
                self.check_result(dict(components=components, required_dependencies=dependencies), ())

    def test_each_exclusion_in_each_source(self):
        for rule, name in EXCLUSIONS:
            for source in SOURCES:
                for token in (name, f'\t {name.upper()}\n'):
                    with self.subTest(rule=rule, source=source, token=token):
                        manifest = dict(components=[], required_dependencies=[])
                        manifest[source] = [token]
                        self.check_result(manifest, ((rule, source, name),))

    def test_normalization_and_distinct_sources(self):
        expected = (
            ('R-140', 'components', 'billing'),
            ('R-143', 'components', 'advanced_rbac'),
        )
        for deps, result in (([], expected), (['billing'], (
            expected[0], ('R-140', 'required_dependencies', 'billing'), expected[1],
        ))):
            with self.subTest(dependencies=deps):
                self.check_result(dict(components=[' BILLING ', 'billing', 'advanced_rbac'],
                                       required_dependencies=deps), result)
        self.check_result(dict(components=['meſſengers'], required_dependencies=[]),
                          (('R-146', 'components', 'messengers'),))

    def test_sorted_unique_repeat_permutation_and_isolation(self):
        expected = (
            ('M-02', 'components', 'advanced_org_permissions'),
            ('M-02', 'components', 'autoscaling'),
            ('M-02', 'components', 'duration_forecast'),
            ('M-02', 'components', 'multiple_campaign_managers'),
            ('M-02', 'components', 'plugin_skill_library'),
            ('M-02', 'required_dependencies', 'autoscaling'),
            ('R-140', 'required_dependencies', 'billing'),
            ('R-148', 'components', 'visual_bpmn_editor'),
        )
        components = ['visual_bpmn_editor', 'plugin_skill_library', 'multiple_campaign_managers',
                      'autoscaling', 'duration_forecast', 'advanced_org_permissions']
        dependencies = ['billing', 'sqlite', ' AUTOSCALING ']
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                manifest = dict(components=components[::-1] * 2 if reverse else components.copy(),
                                required_dependencies=dependencies[::-1] * 2 if reverse else dependencies.copy())
                self.check_result(manifest, expected)
                self.check_result(manifest, expected)
                self.check_result(dict(components=[], required_dependencies=[]), ())

    def test_exact_matches_only(self):
        for source in SOURCES:
            with self.subTest(source=source):
                manifest = dict(components=[], required_dependencies=[])
                manifest[source] = ['basic_roles', 'qa_checklist', 'workflow', 'visual_bpmn_editor_docs',
                                    'advanced rbac', 'bill ing', 'no billing here']
                for _, name in EXCLUSIONS:
                    manifest[source].extend([f'{name}_docs', f'not_{name}'])
                self.check_result(manifest, ())

    def test_excluded_neither_reports_nor_suppresses(self):
        for source in (None, *SOURCES):
            for rule, name in (('R-145', '1c'), ('M-02', 'autoscaling')):
                with self.subTest(source=source, name=name):
                    manifest = dict(components=[], required_dependencies=[], excluded=['1c', 'autoscaling'])
                    if source is not None:
                        manifest[source] = [name]
                    self.check_result(manifest, () if source is None else ((rule, source, name),))

    def test_invalid_manifest_type(self):
        for value in (None, [], 'components', 42, [('components', []), ('required_dependencies', [])]):
            with self.subTest(value=value):
                self.check_invalid(value)

    def test_missing_keys(self):
        for manifest in ({}, {'components': []}, {'required_dependencies': []}, {'excluded': []}):
            with self.subTest(manifest=manifest):
                self.check_invalid(manifest)

    def test_unknown_keys(self):
        for key in ('optional', ' Components ', 1):
            with self.subTest(key=key):
                self.check_invalid({'components': [], 'required_dependencies': [], key: []})

    def test_invalid_list_type(self):
        for key in (*SOURCES, 'excluded'):
            for value in ('core', '', ('core',), {}, {'core'}, 0, None, False):
                with self.subTest(key=key, value=value):
                    manifest = dict(components=[], required_dependencies=[], excluded=[])
                    manifest[key] = value
                    self.check_invalid(manifest)

    def test_invalid_identifier(self):
        for key in (*SOURCES, 'excluded'):
            for value in ('', ' \t\n', 1, False, None, [], {}, b'core'):
                with self.subTest(key=key, value=value):
                    manifest = dict(components=['core'], required_dependencies=['sqlite'], excluded=[])
                    manifest[key] = ['ok', value]
                    self.check_invalid(manifest)

    def test_invalid_structure_takes_priority_over_findings(self):
        for key in (*SOURCES, 'excluded'):
            with self.subTest(key=key):
                manifest = dict(components=[' BILLING '], required_dependencies=['1c'], excluded=[])
                manifest[key].append(' ')
                self.check_invalid(manifest)
                self.check_result(dict(components=['core'], required_dependencies=[], excluded=[]), ())
