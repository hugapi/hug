import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/explorer.dart';
import 'package:hug_studio_flutter/launch_actions.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const _project = 'Run project browser';
const _package = 'Run package browser';
const _note =
    'Browsing imports no project code. Review a module separately before running it.';
const _file = 'cargo/domestic/prices.py';
const _tool = {
  'target': 8,
  'name': 'quote',
  'file': _file,
  'surfaces': <String>[],
};
const _scopes = [
  {'scope': 'project', 'kind': 'project', 'count': 1},
  {'scope': 'cargo', 'kind': 'package', 'count': 1},
  {'scope': 'cargo/domestic', 'kind': 'package', 'count': 1},
  {'scope': _file, 'kind': 'module', 'count': 1},
];

Data _plan(String scope) => {
  'scope': scope,
  'run_scope': _file,
  'layout': 'sidebar',
  'scopes': _scopes,
  'entries': [
    {..._tool, 'eligible': true},
  ],
};

Data _catalog({bool directory = true}) => {
  if (directory) 'project_browser': true,
  'targets': [_tool],
  'adaptive': _plan(directory ? 'project' : _file),
};

Data _tree(String module) {
  final String? next = switch (module) {
    '' => 'cargo',
    'cargo' => 'cargo.domestic',
    'cargo.domestic' => 'cargo.domestic.prices',
    _ => null,
  };
  return {
    'deferred': true,
    'project_browser': true,
    'module': module,
    'module_kind': switch (module) {
      '' => 'project',
      'cargo' => 'namespace',
      'cargo.domestic' => 'package',
      _ => 'source',
    },
    'modules': [
      if (next != null) {'name': next, 'kind': 'module'},
    ],
  };
}

class _Host {
  final calls = <Data>[];
  Data override = {};
  Data status = {'running': false};
  String? surface;
  Future<Data> call(Data message) async {
    calls.add(message);
    switch (message['op']) {
      case 'project_tree':
        return _tree(message['module']);
      case 'adaptive_scope':
        return {'adaptive': _plan(message['scope'])};
      case 'runstatus':
        return status;
      case 'project_browser_review':
        surface = message['surface'];
        final String package = message['package'];
        final name = package.isEmpty ? 'Project' : package;
        return {
          'package': package,
          'kind': surface,
          'approval': 'one',
          'name': name,
          'target': name,
          'route': '/',
          'review': _note,
          ...override,
        };
      case 'project_browser_start':
        return status = {
          'running': true,
          'kind': surface,
          'id': 'child',
          'name': 'Picker',
          if (surface == 'flutter_web')
            'url': 'http://127.0.0.1:53000/#${'aa' * 32}',
        };
      case 'stop':
        return status = {'running': false};
      default:
        throw StateError('Unexpected call ${message['op']}');
    }
  }
}

Future<void> _tap(WidgetTester t, String text) async {
  final item = find.text(text);
  await t.ensureVisible(item);
  await t.pumpAndSettle();
  await t.tap(item);
  await t.pumpAndSettle();
}

Future<_Host> _show(WidgetTester t, Data project) async {
  final host = _Host();
  await t.pumpWidget(
    MaterialApp(
      builder: (_, child) => LaunchStatus(child: child!),
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () => explore(context, host.call, project),
            child: const Text('Start'),
          ),
        ),
      ),
    ),
  );
  await _tap(t, 'Start');
  expect(host.calls, isEmpty);
  return host;
}

void main() {
  testWidgets(
    'One tool still offers the picker separately, with one live Stop',
    (t) async {
      final host = await _show(t, _catalog());
      expect(find.text('Run app'), findsOneWidget);
      await _tap(t, _project);
      expect(host.calls, [
        {'op': 'runstatus'},
      ]);
      await _tap(t, 'Browser');
      expect(host.calls.last, {
        'op': 'project_browser_review',
        'package': '',
        'surface': 'flutter_web',
      });
      expect(find.text('Entire project'), findsOneWidget);
      expect(find.text(_note), findsOneWidget);
      expect(find.text('Trust and run'), findsNothing);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      expect(host.calls, hasLength(2));
      await _tap(t, _project);
      await _tap(t, 'Browser');
      await _tap(t, 'Open picker');
      expect(host.calls.last, {
        'op': 'project_browser_start',
        'package': '',
        'approval': 'one',
        'trust': true,
      });
      expect(find.text('Copy private link'), findsOneWidget);
      expect(find.textContaining('http://'), findsNothing);
      await _tap(t, 'Close');
      expect(find.text('Running app'), findsOneWidget);
      expect(find.text(_project), findsNothing);
      await _tap(t, 'Running app');
      await _tap(t, 'Stop app');
      expect(host.calls.last, {'op': 'stop', 'id': 'child'});
      await _tap(t, 'Close');
      expect(find.text(_project), findsOneWidget);
      expect(find.text('Run app'), findsOneWidget);
      expect(
        host.calls.where((m) => m['op'] == 'project_browser_start'),
        hasLength(1),
      );
    },
  );

  testWidgets(
    'Adaptive navigation uses the whole selected package regardless of filters',
    (t) async {
      final host = await _show(t, _catalog());
      for (final folder in ['cargo', 'cargo/domestic']) {
        await _tap(t, 'Packages and modules (1)');
        await _tap(t, folder);
      }
      expect(find.text(_project), findsNothing);
      await t.enterText(find.byType(TextField).first, 'no matches');
      await t.pumpAndSettle();
      await _tap(t, _package);
      await _tap(t, 'Desktop');
      expect(host.calls.last, {
        'op': 'project_browser_review',
        'package': 'cargo.domestic',
        'surface': 'flutter_native',
      });
      expect(find.text('Package · cargo.domestic'), findsOneWidget);
      await _tap(t, 'Open picker');
      expect(host.calls.last, {
        'op': 'project_browser_start',
        'package': 'cargo.domestic',
        'approval': 'one',
        'trust': true,
      });
      expect(find.text('Copy private link'), findsNothing);
      await _tap(t, 'Stop app');
      await _tap(t, 'Close');
      await _tap(t, 'Project');
      expect(find.text(_package), findsNothing);
      expect(find.text(_project), findsOneWidget);
    },
  );

  testWidgets(
    'A narrow lazy folder stays deferred through navigation, picker and Stop',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(348, 840);
      addTearDown(t.view.resetPhysicalSize);
      addTearDown(t.view.resetDevicePixelRatio);
      final host = await _show(t, _tree(''));
      expect(find.text(_project), findsOneWidget);
      await _tap(t, 'cargo');
      expect(find.text(_package), findsOneWidget);
      await _tap(t, 'cargo.domestic');
      await _tap(t, _package);
      await _tap(t, 'Browser');
      expect(host.calls.last, {
        'op': 'project_browser_review',
        'package': 'cargo.domestic',
        'surface': 'flutter_web',
      });
      await _tap(t, 'Open picker');
      await _tap(t, 'Close');
      await _tap(t, 'cargo.domestic.prices');
      expect(find.text(_project), findsNothing);
      expect(find.text(_package), findsNothing);
      await _tap(t, 'App status');
      await _tap(t, 'Stop app');
      expect(host.calls.last, {'op': 'stop', 'id': 'child'});
      expect(host.calls.map((m) => m['op']), isNot(contains('project')));
      expect(host.calls.map((m) => m['op']), isNot(contains('open')));
    },
  );

  testWidgets('Cannot start a different scope or substitute a module review', (
    t,
  ) async {
    final host = await _show(t, _catalog());
    for (final bad in <Data>[
      {'name': 'other'},
      {'package': 'cargo'},
      {'target': 'file.py'},
      {'route': '/other'},
      {'kind': 'flutter_native'},
      {'file': _file},
      {'review': ''},
      {'approval': ''},
    ]) {
      host.override = bad;
      await _tap(t, _project);
      await _tap(t, 'Browser');
      expect(find.text('Open picker'), findsNothing);
      expect(find.textContaining('does not match'), findsOneWidget);
      await _tap(t, 'Close');
    }
    expect(
      host.calls.map((m) => m['op']),
      isNot(contains('project_browser_start')),
    );
  });

  testWidgets('An explicit file stays on module Run only', (t) async {
    await _show(t, _catalog(directory: false));
    expect(find.text('Run app'), findsOneWidget);
    expect(find.text(_project), findsNothing);
    expect(find.text(_package), findsNothing);
  });

  testWidgets('An unavailable deferred capability never grants a picker', (
    t,
  ) async {
    await _show(t, {..._tree(''), 'project_browser': false});
    await _tap(t, 'cargo');
    expect(find.text(_package), findsNothing);
  });

  testWidgets('A literal dotted folder never aliases another Python package', (
    t,
  ) async {
    await _show(t, {
      'project_browser': true,
      'targets': [_tool],
      'adaptive': {
        ..._plan('cargo.domestic'),
        'scopes': [
          {'scope': 'cargo.domestic', 'kind': 'package'},
        ],
      },
    });
    expect(find.text(_package), findsNothing);
    expect(find.text(_project), findsNothing);
  });
}
