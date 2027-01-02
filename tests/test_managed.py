#!/usr/bin/env python3
"""纳管合规巡检单测：索引、独立源码、受管登记与 stage 证据（隔离临时目录）。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import guard  # noqa: E402


def make_projs(base: Path) -> Path:
    projs = base / 'projs'
    for d in ('apps/demo-a', 'apps/svc-rain-cicd', 'patches/demo-b',
              'services/demo-a', 'services/svc-rain-cicd/catalog',
              'services/orphan-svc', 'stage/demo-a'):
        (projs / d).mkdir(parents=True, exist_ok=True)
    (projs / 'README.md').write_text(
        '# 索引\n| [demo-a](apps/demo-a) | x |\n| [svc-rain-cicd](services/svc-rain-cicd) | x |\n'
        '| [demo-b](patches/demo-b) | x |\n', encoding='utf8')
    import subprocess
    for d in ('apps/demo-a', 'apps/svc-rain-cicd', 'patches/demo-b'):
        subprocess.run(['git', 'init', '-q', str(projs / d)], check=True)
    # demo-a 有 stage 证据，svc-rain-cicd 无（应报）。
    (projs / 'stage/demo-a/DEPLOY.json').write_text(
        json.dumps({'status': 'ok', 'source_git': {'dirty': False}}), encoding='utf8')
    (projs / 'services/svc-rain-cicd/catalog/demo-a.json').write_text('{}', encoding='utf8')
    return projs


class ManagedProjectsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.projs = make_projs(Path(tmp.name))
        patcher = mock.patch.dict(os.environ, {'RAIN_PROJS_DIR': str(self.projs)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reports_catalog_and_stage_and_orphan(self):
        issues = guard.check_managed_projects({})
        joined = '\n'.join(issues)
        # orphan-svc 无独立源码 → 违规。
        self.assertIn('orphan-svc 部署根缺独立源码', joined)
        # demo-b 与 orphan-svc 未入 catalog；svc-rain-cicd 自身豁免。
        self.assertIn('未入受管迁移登记：orphan-svc', joined)
        # svc-rain-cicd 缺 stage 证据；demo-a 有。
        self.assertIn('缺 stage 验证证据：orphan-svc、svc-rain-cicd', joined)
        # 三个 git 项目均有索引条目，不报索引缺失。
        self.assertNotIn('未入项目索引', joined)

    def test_dirty_stage_evidence_rejected(self):
        path = self.projs / 'stage/demo-a/DEPLOY.json'
        path.write_text(json.dumps({'status': 'ok', 'source_git': {'dirty': True}}),
                        encoding='utf8')
        joined = '\n'.join(guard.check_managed_projects({}))
        self.assertIn('缺 stage 验证证据：demo-a、orphan-svc、svc-rain-cicd', joined)

    def test_ignore_and_unindexed_project(self):
        # 新增一个无索引 git 项目 → 报未入索引；进 ignore 后不再报。
        import subprocess
        new = self.projs / 'apps/ghost'
        new.mkdir()
        subprocess.run(['git', 'init', '-q', str(new)], check=True)
        self.assertIn('ghost 未入项目索引', '\n'.join(guard.check_managed_projects({})))
        joined = '\n'.join(guard.check_managed_projects({'ignore': ['ghost']}))
        self.assertNotIn('ghost', joined)


if __name__ == '__main__':
    unittest.main()
