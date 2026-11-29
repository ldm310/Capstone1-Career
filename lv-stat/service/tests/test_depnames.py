"""B7 의존성·import 이름 읽기(s2/depnames.py, 2판 고침 1) 시험.

- depnames는 순수 모듈(re·json·fnmatch만, s2lib를 부르지 않음)이라 같은 프로세스에서 부른다.
- 글은 모두 지어낸 줄이다. 네트워크는 쓰지 않는다.
- 맞춤(match)은 정의 파일 detect 꼴(C1, R3)이다. 정의 파일 시험(test_defs_build)의 c1_match와 같은 뜻이고, pypi는 PEP 503으로
  맞추며 pub·go는 의존성 생태계(같거나, 끝이 '/'·'*'이면 접두사)다.
- 앞쪽 시험은 계획의 시험 목록 그대로다. '목록 밖' 시험은 규칙이 정하지 않은 꼴(주석·여러 줄·다른 묶음)에서 고른 동작을 고정한다.
"""
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "s2"))

import depnames as D  # noqa: E402


class DepNamesTest(unittest.TestCase):
    def test_prefixes(self):
        self.assertEqual(D.PREFIXES, ('npm', 'pypi', 'maven', 'pub', 'go', 'java', 'py', 'js'))

    def test_dep_eco(self):
        self.assertEqual(D.dep_eco("web/package.json"), "npm")
        self.assertEqual(D.dep_eco("requirements-dev.txt"), "pypi")
        self.assertEqual(D.dep_eco("svc/pyproject.toml"), "pypi")
        self.assertEqual(D.dep_eco("app/build.gradle.kts"), "maven")
        self.assertEqual(D.dep_eco("pubspec.yaml"), "pub")
        self.assertEqual(D.dep_eco("go.mod"), "go")
        self.assertIs(D.dep_eco("Cargo.toml"), None)
        self.assertIs(D.dep_eco("package-lock.json"), None)

    def test_import_eco(self):
        self.assertEqual(D.import_eco("a.kt"), "java")
        self.assertEqual(D.import_eco("n.ipynb"), "py")
        self.assertEqual(D.import_eco("App.vue"), "js")
        self.assertIs(D.import_eco("main.dart"), None)
        self.assertIs(D.import_eco("main.go"), None)

    def test_dep_names_npm(self):
        self.assertEqual(D.dep_names("web/package.json", '{\n  "name": "web",\n  "dependencies": {\n    "react": "^18.2.0",\n'
                                                         '    "@supabase/supabase-js": "2.0.0"\n  },\n  "devDependencies": {\n    "vite": "5.0.0"\n  }\n}\n'),
                         [("react", 4), ("@supabase/supabase-js", 5), ("vite", 8)])

    def test_dep_names_pypi(self):
        self.assertEqual(D.dep_names("requirements.txt", "# web\nFastAPI==0.110\nlangchain_openai>=0.1 ; python_version>'3.9'\n-r base.txt\nuvicorn[standard]\ngit+https://x/y.git\n"),
                         [("fastapi", 2), ("langchain-openai", 3), ("uvicorn", 5)])
        self.assertEqual(D.dep_names("pyproject.toml", '[project]\ndependencies = [\n  "Django>=5",\n  "psycopg[binary]",\n]\n[tool.poetry.dependencies]\npython = "^3.11"\nredis = "^5"\n'),
                         [("django", 3), ("psycopg", 4), ("redis", 8)])
        self.assertEqual(D.dep_names("Pipfile", '[packages]\nflask = "*"\n[dev-packages]\npytest = "*"\n'), [("flask", 2), ("pytest", 4)])
        self.assertEqual(D.dep_names("setup.py", "setup(\n    install_requires=[\n        'boto3>=1.0',\n        \"sqlalchemy\",\n    ],\n)\n"),
                         [("boto3", 3), ("sqlalchemy", 4)])

    def test_dep_names_maven(self):
        self.assertEqual(D.dep_names("pom.xml", "<project>\n<parent>\n<groupId>org.springframework.boot</groupId>\n"
                                                "<artifactId>spring-boot-starter-parent</artifactId>\n</parent>\n<dependencies>\n<dependency>\n"
                                                "<groupId>org.mybatis</groupId>\n<artifactId>mybatis</artifactId>\n</dependency>\n</dependencies>\n</project>\n"),
                         [("org.springframework.boot:spring-boot-starter-parent", 4), ("org.mybatis:mybatis", 9)])
        self.assertEqual(D.dep_names("build.gradle.kts", "plugins {\n  id(\"org.springframework.boot\") version \"3.2.0\"\n}\ndependencies {\n"
                                                         "  implementation(\"org.springframework.boot:spring-boot-starter-data-jpa\")\n"
                                                         "  runtimeOnly(\"com.mysql:mysql-connector-j:8.3.0\")\n}\n"),
                         [("org.springframework.boot:spring-boot-starter-data-jpa", 5), ("com.mysql:mysql-connector-j", 6)])
        self.assertEqual(D.dep_names("build.gradle", "dependencies {\n    implementation 'org.springframework.boot:spring-boot-starter-web'\n"
                                                     "    testImplementation platform('org.junit:junit-bom:5.10.0')\n}\n"),
                         [("org.springframework.boot:spring-boot-starter-web", 2), ("org.junit:junit-bom", 3)])

    def test_dep_names_pub_go(self):
        self.assertEqual(D.dep_names("pubspec.yaml", "name: app\ndependencies:\n  flutter:\n    sdk: flutter\n  http: ^1.2.0\n  supabase_flutter: ^2.0.0\n"
                                                     "dev_dependencies:\n  flutter_test:\n    sdk: flutter\n"),
                         [("flutter", 3), ("http", 5), ("supabase_flutter", 6), ("flutter_test", 8)])
        self.assertEqual(D.dep_names("go.mod", "module x\n\ngo 1.22\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n\tgolang.org/x/text v0.14.0 // indirect\n)\n"
                                               "require github.com/redis/go-redis/v9 v9.5.0\n"),
                         [("github.com/gin-gonic/gin", 6), ("github.com/redis/go-redis/v9", 9)])

    def test_import_names_py(self):
        self.assertEqual(D.import_names("a.py", "import os\nfrom fastapi import FastAPI\nimport sqlalchemy.orm as orm, json\nfrom google.cloud import bigquery\nfrom . import util\n"),
                         [("os", 1), ("fastapi", 2), ("fastapi.FastAPI", 2), ("sqlalchemy.orm", 3), ("json", 3), ("google.cloud", 4), ("google.cloud.bigquery", 4)])
        self.assertEqual(D.import_names("n.ipynb", '{\n "cells": [\n  {\n   "cell_type": "code",\n   "source": [\n    "import torch\\n",\n'
                                                   '    "from sklearn.model_selection import train_test_split"\n   ]\n  }\n ]\n}\n'),
                         [("torch", 6), ("sklearn.model_selection", 7), ("sklearn.model_selection.train_test_split", 7)])

    def test_notebook_reads_code_cell_sources_only(self):
        # 노트북은 코드 칸의 source만 Python으로 읽는다(최종 검토 고침). 마크다운·raw 칸과 출력(outputs의 text)의 'import …'는 이름이 아니다.
        # 줄 번호는 노트북 파일의 줄이다. source가 한 글자열이거나 한 줄 배열인 꼴도 읽는다(그 줄 번호).
        NB = ('{\n "cells": [\n'
              '  {\n   "cell_type": "markdown",\n   "metadata": {},\n   "source": [\n    "import torch\\n",\n    "from tensorflow import keras"\n   ]\n  },\n'
              '  {\n   "cell_type": "code",\n   "execution_count": 1,\n   "metadata": {},\n   "outputs": [\n    {\n     "name": "stdout",\n'
              '     "output_type": "stream",\n     "text": [\n      "import keras\\n"\n     ]\n    }\n   ],\n'
              '   "source": [\n    "import pandas as pd\\n",\n    "from sklearn import svm"\n   ]\n  },\n'
              '  {\n   "cell_type": "raw",\n   "metadata": {},\n   "source": ["import jax"]\n  },\n'
              '  {\n   "cell_type": "code",\n   "metadata": {},\n   "outputs": [],\n   "source": ["import requests"]\n  },\n'
              '  {\n   "cell_type": "code",\n   "metadata": {},\n   "outputs": [],\n   "source": "import numpy as np\\nimport torch"\n  }\n'
              ' ]\n}\n')
        lines = NB.split("\n")

        def no(part):
            return next(i for i, line in enumerate(lines, 1) if part in line)
        self.assertEqual(D.import_names("n.ipynb", NB),
                         [("pandas", no('"import pandas')), ("sklearn", no('"from sklearn')), ("sklearn.svm", no('"from sklearn')),
                          ("requests", no('"import requests')), ("numpy", no('"import numpy')), ("torch", no('"import numpy'))])
        # 키 차례가 다른 꼴(source가 cell_type보다 먼저): 칸 종류를 알 수 없어 앞판처럼 source를 읽는다(출력은 여전히 읽지 않음)
        UNSORTED = ('{\n "cells": [\n  {\n   "source": [\n    "import os"\n   ],\n   "outputs": [\n    {\n     "text": [\n'
                    '      "import keras"\n     ]\n    }\n   ],\n   "cell_type": "code"\n  }\n ]\n}\n')
        self.assertEqual(D.import_names("n.ipynb", UNSORTED), [("os", 5)])

    def test_import_names_js(self):
        self.assertEqual(D.import_names("a.tsx", "import React from 'react';\nconst axios = require(\"axios\");\nimport('./lazy');\n"
                                                 "export { x } from '@tanstack/react-query';\nimport './a.css';\nimport {\n  useState,\n} from 'preact/hooks';\n"),
                         [("react", 1), ("axios", 2), ("@tanstack/react-query", 4), ("preact/hooks", 8)])
        self.assertEqual(D.import_names("App.vue", "<template><div/></template>\n<script setup>\nimport { ref } from 'vue'\n</script>\n"), [("vue", 3)])

    def test_import_names_java(self):
        self.assertEqual(D.import_names("A.java", "package a;\nimport org.springframework.web.bind.annotation.GetMapping;\nimport static org.junit.Assert.*;\n"),
                         [("org.springframework.web.bind.annotation.GetMapping", 2), ("org.junit.Assert", 3)])
        self.assertEqual(D.import_names("a.kt", "import io.ktor.server.engine.embeddedServer\nimport org.jetbrains.exposed.sql.Table as T\n"),
                         [("io.ktor.server.engine.embeddedServer", 1), ("org.jetbrains.exposed.sql.Table", 2)])

    def test_parse_entry(self):
        self.assertEqual(D.parse_entry("npm:@supabase/"), ("npm", "@supabase/", True))
        self.assertEqual(D.parse_entry("js:react-native-*"), ("js", "react-native-", True))
        self.assertEqual(D.parse_entry("maven:org.springframework.boot:*"), ("maven", "org.springframework.boot:", True))
        self.assertEqual(D.parse_entry("py:fastapi"), ("py", "fastapi", False))
        with self.assertRaises(ValueError):
            D.parse_entry("cargo:tokio")
        with self.assertRaises(ValueError):
            D.parse_entry("react")

    def test_match(self):
        self.assertTrue(D.match("npm:react", "npm", "react"))
        self.assertTrue(D.match("npm:@supabase/", "npm", "@supabase/supabase-js"))
        self.assertTrue(D.match("npm:react-native-*", "npm", "react-native-maps"))
        self.assertTrue(D.match("pypi:langchain_openai", "pypi", "langchain-openai"))
        self.assertTrue(D.match("pypi:psycopg2-binary", "pypi", "Psycopg2_Binary"))
        self.assertTrue(D.match("maven:org.springframework.boot:*", "maven", "org.springframework.boot:spring-boot-starter-web"))
        self.assertTrue(D.match("maven:com.mysql:mysql-connector-j", "maven", "com.mysql:mysql-connector-j"))
        self.assertTrue(D.match("pub:supabase_flutter", "pub", "supabase_flutter"))
        self.assertTrue(D.match("go:github.com/gin-gonic/gin", "go", "github.com/gin-gonic/gin"))
        self.assertTrue(D.match("py:sqlalchemy", "py", "sqlalchemy.orm"))
        self.assertTrue(D.match("py:google.cloud.bigquery", "py", "google.cloud.bigquery"))
        self.assertTrue(D.match("java:org.springframework.boot", "java", "org.springframework.boot.autoconfigure.SpringBootApplication"))
        self.assertTrue(D.match("js:@tanstack/react-query", "js", "@tanstack/react-query/devtools"))
        self.assertTrue(D.match("js:react-native-*", "js", "react-native-maps"))
        self.assertFalse(D.match("npm:react", "npm", "react-dom"))
        self.assertFalse(D.match("js:react", "js", "react-native"))
        self.assertFalse(D.match("npm:react", "js", "react"))
        self.assertFalse(D.match("py:google.cloud.bigquery", "py", "google.cloud"))
        self.assertFalse(D.match("java:org.springframework.boot", "java", "org.springframework.bootstrap.X"))
        self.assertFalse(D.match("maven:org.springframework.boot:*", "maven", "org.springframework.bootx:a"))

    def test_match_file_and_config(self):
        self.assertTrue(D.match_file("Dockerfile", "Dockerfile"))
        self.assertTrue(D.match_file("**/Dockerfile", "api/Dockerfile"))
        self.assertTrue(D.match_file("*.tf", "infra/main.tf"))
        self.assertTrue(D.match_file(".github/workflows/*.yml", ".github/workflows/d.yml"))
        self.assertTrue(D.match_config("mongodb+srv://", "  uri: MongoDB+SRV://u@h/db"))
        self.assertFalse(D.match_file("**/Dockerfile", "Dockerfile"))
        self.assertFalse(D.match_file("Dockerfile", "api/Dockerfile"))
        self.assertFalse(D.match_config("jdbc:mysql:", "jdbc:postgresql://h/db"))

    # 목록 밖: 규칙이 정하지 않은 꼴에서 고른 동작

    def test_more_dependency_tables(self):
        # package.json: 맨 위의 dependencies·devDependencies·peerDependencies·optionalDependencies만(scripts·overrides·안쪽 묶음은 아님), 한 줄 JSON도
        self.assertEqual(D.dep_names("package.json", '{"name":"lib","scripts":{"vite":"vite build"},"peerDependencies":{"react":">=18"},'
                                                     '"optionalDependencies":{"fsevents":"2"},"overrides":{"lodash":"4"},"dependencies":{"react":"18"}}'),
                         [("react", 1), ("fsevents", 1)])
        self.assertEqual(D.dep_names("package.json", '{"config": {"dependencies": {"x": "1"}}}'), [])
        self.assertEqual(D.dep_names("package.json", '{"dependencies": {"a": {"b": "1"}}}'), [("a", 1)])            # 묶음 바로 아래 키만
        # pyproject: optional-dependencies·dependency-groups(인라인 표 안은 아님)·Poetry group. build-system·다른 배열·주석은 아님.
        # 배열 안의 '[…]' 줄은 표 머리가 아니다(그 뒤 dependencies도 [project]의 것)
        self.assertEqual(D.dep_names("pyproject.toml", '[build-system]\nrequires = ["setuptools>=61"]\n[project]\nname = "x"\nkeywords = [\n  ["a"]\n]\n'
                                                       'dependencies = ["requests"]\n'
                                                       '[project.optional-dependencies]\ndev = [\n  # "black",\n  "pytest>=8",\n]\n'
                                                       '[dependency-groups]\nlint = ["ruff", {include-group = "dev"}]\n'
                                                       '[tool.poetry.group.dev.dependencies]\nMy_Pkg = "^1"\n'),
                         [("requests", 8), ("pytest", 12), ("ruff", 15), ("my-pkg", 17)])
        # setup.py: install_requires·extras_require(사전 키는 아님)·tests_require. setup_requires·주석은 아님('=' 뒤 주석도 넘음)
        self.assertEqual(D.dep_names("setup.py", "setup(\n    install_requires=  # 'flask'\n        ['requests'],\n"
                                                 "    extras_require={'pg': ['psycopg2-binary'], 'dev': ['pytest']},\n"
                                                 "    tests_require=('tox',),\n    setup_requires=['wheel'],\n)\n"),
                         [("requests", 3), ("psycopg2-binary", 4), ("pytest", 4), ("tox", 5)])
        # pom: 주석 속 묶음('>'가 든 주석)·exclusion의 id는 아님, 차례 무관, groupId 없는 plugin은 건너뜀, plugin 안의 dependency도 묶음
        self.assertEqual(D.dep_names("pom.xml", "<project>\n<!-- off -> <dependency><groupId>a</groupId><artifactId>b</artifactId></dependency> -->\n<dependencies>\n<dependency>\n"
                                                "<exclusions><exclusion><groupId>x</groupId><artifactId>y</artifactId></exclusion></exclusions>\n"
                                                "<artifactId>c</artifactId><groupId>g</groupId>\n</dependency>\n</dependencies>\n<build><plugins><plugin>\n"
                                                "<artifactId>maven-compiler-plugin</artifactId>\n</plugin>\n"
                                                "<plugin><groupId>org.flywaydb</groupId><artifactId>flyway-maven-plugin</artifactId>\n"
                                                "<dependencies><dependency><groupId>com.mysql</groupId><artifactId>mysql-connector-j</artifactId></dependency></dependencies>\n"
                                                "</plugin></plugins></build>\n</project>\n"),
                         [("g:c", 6), ("org.flywaydb:flyway-maven-plugin", 12), ("com.mysql:mysql-connector-j", 13)])
        # 깨진 XML: 열지 않은(이미 닫은) 태그를 닫으면 넘기고, 닫지 않은 안쪽 태그(version)는 묶음이 닫힐 때 버린다
        self.assertEqual(D.dep_names("pom.xml", "</x><dependency><groupId>g</groupId></groupId><artifactId>a</artifactId><version>1</dependency>\n"),
                         [("g:a", 1)])

    def test_commented_out_names_are_not_read(self):
        # Gradle: // · /* */ 주석은 빼고, 따옴표 글 속의 /*는 주석이 아니다
        self.assertEqual(D.dep_names("build.gradle", "dependencies {\n  // implementation 'a.b:c'\n  /* implementation 'd.e:f'\n"
                                                     "  */ implementation 'g.h:i' // implementation 'j.k:l'\n  include '**/*.java'\n"
                                                     "  implementation \"m.n:o\"\n  /* end */\n}\n"),
                         [("g.h:i", 4), ("m.n:o", 6)])
        self.assertEqual(D.dep_names("requirements.txt", "flask  # web\n# django\nrequests # x\n"), [("flask", 1), ("requests", 3)])   # 줄 끝 주석
        # pubspec: 첫 칸의 주석 줄은 묶음을 끝내지 않는다. dependency_overrides는 읽지 않는다
        self.assertEqual(D.dep_names("pubspec.yaml", "dependencies:\n  # http: ^1.0.0\n# net\n  dio: ^5.0.0 # http\ndependency_overrides:\n  path: ^1.9.0\n"),
                         [("dio", 4)])
        # go.mod: 'require ( // …'도 묶음을 연다. 묶음 안의 주석 줄·replace는 읽지 않는다
        self.assertEqual(D.dep_names("go.mod", "module x\n// require github.com/a/b v1.0.0\nrequire github.com/c/d v1.0.0 // pinned\n"
                                               "replace github.com/e/f => github.com/g/h v1.0.0\nreplace (\n\tgithub.com/i/j => ../j\n)\n"
                                               "require ( // direct\n\t// github.com/k/l v1.0.0\n\tgithub.com/m/n v1.0.0\n)\n"),
                         [("github.com/c/d", 3), ("github.com/m/n", 10)])
        self.assertEqual(D.import_names("a.js", "// import a from 'a'\n/**\n * import b from 'b'\n * require('c')\n */\n// const d = require('d')\n"
                                                "const e = await import('e'); // require('f')\nimport {\n  g, // don't\n} from 'g'\n"),
                         [("e", 7), ("g", 10)])
        self.assertEqual(D.import_names("a.py", "# import os\nimport sys  # import json\n"), [("sys", 2)])
        self.assertEqual(D.import_names("A.java", "// import a.b;\n/* import c.d; */\nimport e.f;\n"), [("e.f", 3)])

    def test_js_import_forms(self):
        # 꾸러미의 import '…', ';' 뒤 두 번째 문장, 가운데의 /* */ 주석, '/*'로 시작하는 줄(읽지 않음)
        self.assertEqual(D.import_names("index.js", "import 'react-native-gesture-handler';\nimport a from 'a'; import b from 'b'\n"
                                                    "import { c /* x */ } from 'c'\n/* const d = require('d') */\n"),
                         [("react-native-gesture-handler", 1), ("a", 2), ("b", 2), ("c", 3)])
        # import 절의 꼴: type, 기본 이름과 {…}, * as 이름, export *
        self.assertEqual(D.import_names("a.ts", "import type { NextPage } from 'next'\nimport React, { useState } from 'react'\n"
                                                "import * as R from 'ramda'\nexport * from 'zod'\n"),
                         [("next", 1), ("react", 2), ("ramda", 3), ("zod", 4)])

    def test_long_or_broken_files_stay_fast(self):
        # 남의 레포 파일은 길거나 깨져 있을 수 있다. 읽는 시간은 길이에 비례해야 한다(각 1초 안). 고치기 전에는 이 크기에서
        # 몇 초씩 걸리거나(파일 끝까지 되읽음) 끝나지 않았다(닫지 않은 { 안의 주석 줄을 나눠 읽는 길이 너무 많음)
        cases = [
            ("consts.ts", "import x from 'x'\n" + "export const a = 1\n" * 6000, [("x", 1)]),   # 따옴표·';' 없는 줄들(상수 파일)
            ("a.tsx", "import {" + "a, // c\n" * 3000, []),                                      # 닫지 않은 { 안의 // 주석 줄
            ("a.tsx", "require('a') " * 20000, [("a", 1)]),                                       # 아주 긴 한 줄
            ("build.gradle", "/* implementation 'a:b'\n" * 9000, []),                             # 닫지 않은 /*는 파일 끝까지 주석
            ("pom.xml", "<!-- x\n" * 12000, []),                                                  # 닫지 않은 <!--
            ("pom.xml", "<![CDATA[ x\n" * 12000, []),                                             # 닫지 않은 CDATA
            ("pom.xml", "<!x\n" * 40000, []),                                                     # 닫지 않은 <!…>
            ("pom.xml", "<a b\n" * 10000, []),                                                    # 닫지 않은 태그
            ("pom.xml", "<a>" * 12000 + "</b>" * 12000, []),                                      # 열지 않은 태그를 닫음
            # 긴 빈칸·점·이름 줄: 같은 글자를 받는 두 수량자가 붙어 있으면 고치기 전에는 세제곱(앞 셋)·제곱으로 늘었다
            ("pyproject.toml", "[" + " " * 2500, []),                                             # 표 머리 [ 뒤 빈칸
            ("a.py", "from" + " " * 2500 + "x\n", []),                                            # from 뒤 빈칸
            ("n.ipynb", '{\n "cells": [\n  {\n   "cell_type": "code",\n   "source": [\n    "from' + " " * 2500 + 'x"\n   ]\n  }\n ]\n}\n', []),   # 노트북 코드 칸 줄의 같은 글
            ("pyproject.toml", "[a" + " " * 40000 + "b]\n[tool.poetry.dependencies]\nredis = 1\n", [("redis", 3)]),   # 표 이름 속 빈칸
            ("a.py", "from " + "." * 30000 + "x\n", []),                                          # 상대 import의 긴 점
            ("a.py", "from ." + " " * 80000 + "x\n", []),                                         # 점 뒤 빈칸
            ("build.gradle", "dependencies {\n  implementation /*" + " " * 20000 + "*/ libs.spring\n}\n", []),   # 설정 이름 뒤 큰 주석(빈칸이 됨)
            ("a.ts", "import *" + " " * 40000 + "x\n", []),                                       # import * 뒤 빈칸
            ("pom.xml", "<" + "a" * 20000, []),                                                   # 닫지 않은 긴 태그 이름
        ]
        for path, text, want in cases:
            with self.subTest(path=path, head=text[:16]):
                started = time.perf_counter()
                got = D.dep_names(path, text) if D.dep_eco(path) else D.import_names(path, text)
                self.assertLess(time.perf_counter() - started, 1.0)
                self.assertEqual(got, want)

    def test_python_import_continuation(self):
        # 괄호·역슬래시로 이은 from 묶음은 이름마다 그 줄, 상대 묶음은 이은 줄까지 읽지 않음, ';' 뒤 문장도 읽음, '*'는 이름이 아님
        self.assertEqual(D.import_names("a.py", "from google.cloud import (\n    bigquery,\n    storage as gcs,  # x\n)\nfrom x import a, \\\n    b\n"
                                                "from .m import (\n    c,\n)\nimport os; from y import *\n"),
                         [("google.cloud", 1), ("google.cloud.bigquery", 2), ("google.cloud.storage", 3), ("x", 5), ("x.a", 5), ("x.b", 6),
                          ("os", 10), ("y", 10)])

    def test_match_lowercase_outside_pypi(self):
        # 3단계 규칙 '두 쪽을 소문자로'를 pypi 밖에서 본다(정의 파일에는 py:MySQLdb 같은 대문자 글이 있다)
        self.assertTrue(D.match("py:mysqldb", "py", "MySQLdb.cursors"))
        self.assertTrue(D.match("java:org.hibernate.Session", "java", "org.hibernate.session"))

    def test_choices_outside_rules(self):
        self.assertEqual(D.import_eco("Main.JAVA"), "java")        # 확장자는 s2lib.classify처럼 소문자로 본다
        with self.assertRaises(ValueError):
            D.parse_entry("npm")                                    # ':'가 없음
        self.assertTrue(D.match("go:github.com/aws/", "go", "github.com/aws/aws-sdk-go-v2"))
        self.assertFalse(D.match("go:github.com/redis/go-redis", "go", "github.com/redis/go-redis/v9"))   # go는 의존성 생태계: 하위 경로를 따로 보지 않음
        self.assertFalse(D.match("pub:supabase", "pub", "supabase_flutter"))

    def test_leading_bom_and_empty_body(self):
        # s2는 파일을 utf-8로 풀어 BOM(U+FEFF)이 글 앞에 남는다. BOM은 글이 아니므로 첫 줄의 이름도 읽는다(줄 번호는 그대로)
        bom = "\U0000feff"
        self.assertEqual(D.dep_names("requirements.txt", bom + "numpy==1\nflask\n"), [("numpy", 1), ("flask", 2)])
        self.assertEqual(D.dep_names("pubspec.yaml", bom + "dependencies:\n  http: ^1.2.0\n"), [("http", 2)])
        self.assertEqual(D.import_names("a.py", bom + "import os\n"), [("os", 1)])
        # 접두어 뒤가 비면(끝 '*'를 뗀 뒤) 모든 이름에 맞는 줄이 되므로 ValueError다(정의 파일 검사 5와 같은 뜻)
        for entry in ("npm:", "npm:*", "maven:*"):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                D.parse_entry(entry)


if __name__ == "__main__":
    unittest.main()
