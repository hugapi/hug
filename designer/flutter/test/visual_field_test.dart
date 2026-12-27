import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_field.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, create, exportKey;

const name = 'activity.title';
const inherited = 'Activity · Title';
const diff =
    '+[create_activity.fields."activity.title"]\n+label = "Book title"';

class Session {
  final calls = <Data>[];
  bool stale = false, empty = false, lost = false;
  String writer = create;
  String fieldName = name;
  int version = 0;
  String get revision => 'source-$version';
  Data overrides = {
    'button': 'Add activity',
    'fields': {
      'active': {'label': 'Active today'},
    },
  };
  List<Data> get fields => [
    {
      'name': name,
      'control': 'text',
      'type': 'str',
      'required': true,
      'record_label': inherited,
      'choices': <String>[],
    },
    {
      'name': 'active',
      'control': 'checkbox',
      'type': 'bool',
      'required': false,
      'choices': <String>[],
    },
  ];

  Data get doc => {
    'revision': revision,
    'settings': 'activities.hug.toml',
    'name': 'create_activity',
    'overrides': overrides,
    'fields': fields,
    'defaults': {
      'fields': {
        name: {
          'label': {'value': 'Title'},
          'hint': {'value': null},
        },
        'active': {
          'label': {'value': 'Active'},
          'hint': {'value': null},
        },
      },
    },
  };

  Data get project {
    final source = visualSource();
    source['design']['blocks'] = <Data>[
      {'kind': 'tool', 'id': 'writer', 'target': writer},
    ];
    source['revision'] = 'module-$version';
    source['tools'] = <String, dynamic>{
      ...source['tools'],
      create: <String, dynamic>{
        'target': 1,
        'title': 'Create activity',
        'button': 'Add activity',
        'name': 'create_activity',
        'fields': <Data>[
          for (final field in fields)
            {
              ...field,
              if (field['name'] == name) 'name': fieldName,
              'label': field['name'] == name ? inherited : 'Active',
              ...?overrides['fields']?[field['name']],
            },
        ],
      },
    };
    return {
      'version': 1,
      'targets': <Data>[],
      'adaptive': {'visual': source},
    };
  }

  Future<Data> request(Data payload) async {
    calls.add(payload);
    Data ok(Data value) => {'ok': true, 'result': value};
    final op = payload['op'];
    if (op == 'project') return ok(project);
    if (op == 'rescan') {
      if (lost) return {'ok': false, 'error': 'Module changed on disk'};
      return ok(project);
    }
    if (op == 'adaptive_layout') {
      if (payload.containsKey('digest')) return ok({'saved': true});
      return ok({'diff': '+layout change', 'digest': 'layout'});
    }
    expect(payload['target'], 1);
    if (op == 'open') return ok(empty ? {} : doc);
    expect(payload['revision'], revision);
    expect(payload.keys.toSet(), {
      'op',
      'revision',
      'target',
      'overrides',
      if (op == 'save') 'digest',
    });
    if (op == 'review') return ok({'diff': diff, 'digest': 'accept-$revision'});
    if (op == 'save') {
      expect(payload['digest'], 'accept-$revision');
      if (stale) return {'ok': false, 'error': 'Presentation changed on disk.'};
      overrides = payload['overrides'];
      version++;
      return ok(doc);
    }
    throw StateError('Unexpected $op');
  }
}

Future<void> click(WidgetTester t, Finder f) async {
  await t.ensureVisible(f);
  await t.pump();
  await t.tapAt(t.getCenter(f));
  await t.pump();
  await t.pump(const Duration(milliseconds: 350));
  if (find.byType(AlertDialog).evaluate().isEmpty) await t.pumpAndSettle();
}

Finder box(String label) => find.byWidgetPredicate(
  (w) => w is TextField && w.decoration?.labelText == label,
);
VisualPreview preview(WidgetTester t) => t.widget(find.byType(VisualPreview));
Future<void> open(
  WidgetTester t,
  Session session, {
  double width = 1460,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = Size(width, 950);
  addTearDown(t.view.reset);
  expect(session.project['adaptive'], isNotNull);
  await t.pumpWidget(Studio(request: session.request));
  await t.pumpAndSettle();
  final pane = width < 580 ? 1 : 0;
  await click(t, find.byKey(ValueKey('select:$pane:writer/$name')));
  expect(find.text('Edit field'), findsOneWidget);
  expect(session.calls.single['op'], 'project');
}

Future<void> edit(WidgetTester t) async {
  await click(t, find.text('Edit field'));
  await t.enterText(box('Field label'), 'Book title');
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'Refresh follows the function but never a removed field or a rebound placement',
    (t) async {
      final session = Session();
      await open(t, session);
      final refresh = find.bySemanticsLabel('Refresh from disk');
      await click(t, refresh);
      expect(preview(t).selected, 'writer/$name');
      session.fieldName = 'activity.caption';
      await click(t, refresh);
      expect(preview(t).selected, 'writer');
      expect(find.textContaining('Run from field'), findsNothing);
      expect(find.text('Run from tool create_activity'), findsOneWidget);
      session.writer = exportKey;
      await click(t, refresh);
      expect(preview(t).selected, isNull);
      expect(find.textContaining('Run from '), findsNothing);
      expect(session.calls.map((m) => m['op']), [
        'project',
        'rescan',
        'rescan',
        'rescan',
      ]);
    },
  );

  testWidgets(
    'The selected field uses a separate companion review and a fresh inverse',
    (t) async {
      final session = Session();
      final initial = session.overrides;
      await open(t, session);
      await edit(t);
      expect(find.byType(VisualFieldEditor), findsOneWidget);
      await t.enterText(box('Field hint'), 'Use the cover');
      await t.pumpAndSettle();
      await click(t, find.text('Text rows'));
      await click(t, find.text('3').last);
      final projected = preview(t).blocks.first['form']['fields'];
      expect(projected[0]['label'], 'Book title');
      expect(projected[0]['hint'], 'Use the cover');
      expect(projected[0]['rows'], 3);
      expect(projected[1]['label'], 'Active today');
      expect(preview(t).selected, 'writer/$name');
      expect(session.calls.map((m) => m['op']), ['project', 'open']);
      await click(t, find.byTooltip('Undo input edit'));
      expect(preview(t).blocks.first['form']['fields'][0]['rows'], isNull);
      await click(t, find.byTooltip('Redo input edit'));
      await click(t, find.text('Review field change'));
      expect(find.text(diff), findsOneWidget);
      expect(session.calls.last['overrides'], {
        'button': 'Add activity',
        'fields': {
          'active': {'label': 'Active today'},
          name: {'label': 'Book title', 'hint': 'Use the cover', 'rows': 3},
        },
      });
      await click(t, find.text('Save field change'));
      expect(preview(t).selected, 'writer/$name');
      expect(
        preview(t).blocks.first['form']['fields'][0]['label'],
        'Book title',
      );
      expect(session.calls.map((m) => m['op']), [
        'project',
        'open',
        'review',
        'save',
        'rescan',
      ]);
      await click(t, find.text('Undo field change'));
      expect(session.calls.last['op'], 'open');
      expect(preview(t).blocks.first['form']['fields'][0]['label'], inherited);
      await click(t, find.text('Review field change'));
      expect(session.calls.last['overrides'], initial);
      expect(session.version, 1);
      await click(t, find.text('Save field change'));
      expect(session.version, 2);
      expect(session.overrides, initial);
      session.version++;
      await click(t, find.text('Redo field change'));
      expect(find.textContaining('input changed on disk'), findsOneWidget);
      expect(session.calls.last['op'], 'open');
      expect(find.byType(VisualFieldEditor), findsNothing);
    },
  );

  testWidgets(
    'Cancel and stale confirmation preserve the field without opening Run or touching layout',
    (t) async {
      final session = Session()..stale = true;
      await open(t, session, width: 390);
      await edit(t);
      await click(t, find.text('Review field change'));
      await click(t, find.text('Cancel'));
      expect(session.calls.last['op'], 'review');
      await click(t, find.text('Review field change'));
      await click(t, find.text('Save field change'));
      expect(find.text('Presentation changed on disk.'), findsOneWidget);
      expect(
        t.widget<TextField>(box('Field label')).controller!.text,
        'Book title',
      );
      expect(find.text('Review changes'), findsNothing);
      await click(t, find.byTooltip('Back to layout'));
      await click(t, find.text('Cancel'));
      expect(find.byType(VisualFieldEditor), findsOneWidget);
      await click(t, find.byTooltip('Back to layout'));
      await click(t, find.text('Discard edits'));
      expect(find.text('Edit field'), findsOneWidget);
      expect(session.calls.map((m) => m['op']), [
        'project',
        'open',
        'review',
        'review',
        'save',
      ]);
    },
  );

  testWidgets('Boolean inputs keep their caption and never offer text rows', (
    t,
  ) async {
    final session = Session();
    await open(t, session);
    await click(t, find.byKey(const ValueKey('select:0:writer/active')));
    await click(t, find.text('Edit field'));
    expect(find.text('Text rows'), findsNothing);
    expect(
      t.widget<TextField>(box('Field label')).controller!.text,
      'Active today',
    );
    await click(t, find.byTooltip('Reset Field label'));
    expect(t.widget<TextField>(box('Field label')).controller!.text, 'Active');
    await click(t, find.text('Review field change'));
    expect(session.calls.last['overrides'], {'button': 'Add activity'});
    await click(t, find.text('Cancel'));
  });

  testWidgets(
    'A missing document does not expose controls or submit overrides',
    (t) async {
      final session = Session()..empty = true;
      await open(t, session);
      await click(t, find.text('Edit field'));
      expect(find.textContaining('no longer editable'), findsOneWidget);
      expect(box('Field label'), findsNothing);
      expect(session.calls.map((m) => m['op']), ['project', 'open']);
    },
  );

  testWidgets('Dirty layout gets its own review without a field request', (
    t,
  ) async {
    final session = Session();
    await open(t, session);
    await t.enterText(box('Label (optional)'), 'Header');
    await t.pumpAndSettle();
    await click(t, find.text('Review layout first'));
    expect(find.text('+layout change'), findsOneWidget);
    await click(t, find.text('Cancel'));
    expect(preview(t).blocks.first['label'], 'Header');
    await click(t, find.text('Review layout first'));
    await click(t, find.text('Save changes'));
    expect(find.text('Edit field'), findsOneWidget);
    expect(session.calls.map((m) => m['op']), [
      'project',
      'adaptive_layout',
      'adaptive_layout',
      'adaptive_layout',
      'rescan',
    ]);
  });

  testWidgets(
    'An unconfirmed reload cannot replay a write or expose stale launch actions',
    (t) async {
      final session = Session()..lost = true;
      await open(t, session);
      await edit(t);
      await click(t, find.text('Review field change'));
      await click(t, find.text('Save field change'));
      expect(find.textContaining('could not be verified'), findsOneWidget);
      expect(find.text('Review field change'), findsNothing);
      await t.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await t.sendKeyEvent(LogicalKeyboardKey.keyS);
      await t.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await t.pumpAndSettle();
      expect(session.calls.where((m) => m['op'] == 'save'), hasLength(1));
      expect(session.calls.last['op'], 'rescan');
    },
  );
}
