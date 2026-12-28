import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_field.dart';
import 'package:hug_studio_flutter/visual_design.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:hug_studio_flutter/visual_sources.dart';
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

class Combined extends Session {
  bool marker = true;
  String scope = 'activities.py';
  bool? layoutChanged = true;
  Data? previous;
  String? history;
  @override
  Data get project {
    final next = super.project;
    next['adaptive']['visual']['shared_fields'] = true;
    next['adaptive'] = <String, dynamic>{
      ...next['adaptive'],
      'history': history,
    };
    return next;
  }

  @override
  Future<Data> request(Data payload) async {
    final inverse = payload['op'] == 'adaptive_undo';
    if (!inverse && payload['shared_fields'] == null)
      return super.request(payload);
    calls.add(payload);
    if (!payload.containsKey('digest')) {
      return {
        'ok': true,
        'result': {
          if (marker) ...{
            'shared_fields': true,
            'scope': scope,
            if (layoutChanged != null) 'layout_changed': layoutChanged,
          },
          'review': ['Review both targets'],
          'diff': '+layout change\n$diff',
          'digest': 'combined',
        },
      };
    }
    expect(payload['digest'], 'combined');
    if (stale) return {'ok': false, 'error': 'Presentation changed on disk.'};
    final old = overrides;
    if (inverse) {
      overrides = previous!;
      history = history == 'undo' ? 'redo' : 'undo';
    } else {
      final fields = <String, dynamic>{...overrides['fields']};
      for (final field in payload['shared_fields']) {
        final key = field['name'];
        if (field['values'].isEmpty) {
          fields.remove(key);
        } else {
          fields[key] = field['values'];
        }
      }
      overrides = {...overrides, 'fields': fields};
      history = 'undo';
    }
    previous = old;
    version++;
    return {
      'ok': true,
      'result': {'saved': true},
    };
  }
}

Future<void> stage(WidgetTester t) async {
  await t.enterText(box('Label (optional)'), 'Header');
  await t.pumpAndSettle();
  await edit(t);
  await click(t, find.text('Apply to draft'));
}

void main() {
  test('Field sources follow a staged reset, undo and the active editor without copying inputs', () {
    final session = Combined();
    final source = session.project['adaptive']['visual'];
    final field = source['tools'][create]['fields'][0] as Data;
    field.addAll({
      'automatic': {'label': inherited, 'rows': 4},
      'saved': {'label': inherited, 'hint': 'On disk'},
      'default': 'Never show',
      'hint': 'On disk',
      'rows': 4,
    });
    final model = VisualDesign(source);
    final input = model.inputAt('writer/$name')!;
    Map<String, SourceTrace> traces(List<Data> blocks) => placementSources(
      blocks.firstWhere((b) => b['id'] == 'writer'),
      {'wide'},
      field: name,
    );
    final saved = traces(model.preview);
    expect(saved['label']!.current.owner, 'Saved');
    expect(saved['label']!.inherited!.owner, 'Automatic');
    expect(saved['rows']!.current.owner, 'Automatic');
    expect(saved.keys, unorderedEquals(['label', 'hint', 'rows']));
    final draft = {'label': 'New title', 'hint': 'On disk'};
    final editing = traces(
      model.fieldPreview(input, {...draft, 'rows': 4}, draft),
    );
    expect(editing['label']!.current.owner, 'Draft');
    expect(editing['label']!.inherited!.value, inherited);
    expect(editing['hint']!.current.owner, 'Saved');
    expect(traces(model.preview)['label']!.current.owner, 'Saved');
    model.stageField(input, session.revision, {}, {
      'label': inherited,
      'hint': null,
      'rows': 4,
    });
    final cleared = traces(model.preview);
    expect(cleared['label']!.current.owner, 'Automatic');
    expect(cleared.containsKey('hint'), isFalse);
    expect(model.proposal().toString(), isNot(contains('Never show')));
    model.step(redo: false);
    expect(traces(model.preview)['hint']!.current.value, 'On disk');
  });

  test('Restoring layout retains only staged overrides, prevents hiding, and unstages cleanly', () {
    final session = Combined();
    final model = VisualDesign(session.project['adaptive']['visual']);
    final input = model.inputAt('writer/$name')!;
    final original = VisualDesign(session.project['adaptive']['visual'])
        .proposal();
    model.edit(() => model.draft['layout'] = 'stack');
    model.stageField(
      input,
      session.revision,
      {'hint': 'Copy'},
      {'label': inherited, 'hint': 'Copy'},
    );
    model.edit(() => model.draft['layout'] = 'inherit');
    expect(model.dirty, isTrue);
    expect((model.proposal()..remove('shared_fields')), original);
    model.exclude(create);
    expect(model.rejection, contains('staged field changes'));
    expect(model.inputAt('writer/$name'), input);
    model.stageField(input, session.revision, null, {});
    expect(model.dirty, isFalse);
    expect(model.proposal(), original);
  });

  testWidgets('Field-only undo identifies a previously edited module', (
    t,
  ) async {
    final session = Combined()
      ..history = 'undo'
      ..scope = 'other.py'
      ..layoutChanged = false;
    await open(t, session);
    await click(t, find.byTooltip('Undo'));
    expect(find.text('Review shared fields'), findsOneWidget);
    expect(find.textContaining('Module · other.py'), findsOneWidget);
    expect(find.text('Undo shared fields'), findsOneWidget);
    await click(t, find.text('Cancel'));
    expect(session.version, 0);
  });

  testWidgets('Saving shared fields retires an earlier standalone inverse', (
    t,
  ) async {
    final session = Combined();
    await open(t, session);
    await edit(t);
    await click(t, find.text('Review field change'));
    await click(t, find.text('Save field change'));
    expect(find.text('Undo field change'), findsOneWidget);
    await t.enterText(box('Label (optional)'), 'Header');
    await t.pumpAndSettle();
    await click(t, find.text('Edit field'));
    await t.enterText(box('Field hint'), 'Check cover');
    await t.pumpAndSettle();
    await click(t, find.text('Apply to draft'));
    await click(t, find.text('Review changes'));
    expect(session.calls.last['shared_fields'].single['values'], {
      'label': 'Book title',
      'hint': 'Check cover',
    });
    await click(t, find.text('Save changes'));
    expect(find.text('Undo field change'), findsNothing);
    await click(t, find.byTooltip('Undo'));
    await click(t, find.text('Undo layout and fields'));
    expect(find.text('Undo field change'), findsNothing);
    expect(preview(t).blocks.first['form']['fields'][0]['label'], 'Book title');
  });

  testWidgets(
    'One review for a layout and sparse shared edits with local and saved undo',
    (t) async {
      final session = Combined();
      await open(t, session);
      await stage(t);
      String label() => preview(t).blocks.first['form']['fields'][0]['label'];
      expect(label(), 'Book title');
      expect(session.calls.map((m) => m['op']), ['project', 'open']);
      await click(t, find.byTooltip('Undo'));
      expect(label(), inherited);
      expect(preview(t).blocks.first['label'], 'Header');
      await click(t, find.byTooltip('Redo'));
      await click(t, find.text('Edit field'));
      expect(label(), 'Book title');
      await t.enterText(box('Field hint'), 'Use cover');
      await t.pumpAndSettle();
      await click(t, find.text('Apply to draft'));
      await click(t, find.byKey(const ValueKey('select:0:writer/active')));
      await click(t, find.text('Edit field'));
      await click(t, find.byTooltip('Reset Field label'));
      await click(t, find.text('Apply to draft'));
      expect(preview(t).blocks.first['form']['fields'][1]['label'], 'Active');
      await click(t, find.text('Review changes'));
      expect(find.text('Review layout and shared fields'), findsOneWidget);
      expect(find.textContaining('Review both targets'), findsOneWidget);
      expect(session.calls.last.containsKey('_fields'), isFalse);
      expect(session.calls.last['shared_fields'], [
        {
          'target': 1,
          'name': name,
          'control': 'text',
          'revision': 'source-0',
          'values': {'label': 'Book title', 'hint': 'Use cover'},
        },
        {
          'target': 1,
          'name': 'active',
          'control': 'checkbox',
          'revision': 'source-0',
          'values': {},
        },
      ]);
      await click(t, find.text('Cancel'));
      expect(session.version, 0);
      expect(label(), 'Book title');
      await click(t, find.text('Review changes'));
      await click(t, find.text('Save changes'));
      expect(label(), 'Book title');
      await click(t, find.byTooltip('Undo'));
      expect(find.textContaining('Review both targets'), findsOneWidget);
      await click(t, find.text('Undo layout and fields'));
      expect(label(), inherited);
      await click(t, find.byTooltip('Redo'));
      await click(t, find.text('Redo layout and fields'));
      expect(label(), 'Book title');
      expect(session.version, 3);
    },
  );

  testWidgets(
    'Missing combined receipt or stale save retains the staged label',
    (t) async {
      final session = Combined()..marker = false;
      await open(t, session);
      await stage(t);
      await click(t, find.text('Review changes'));
      expect(
        find.textContaining('did not match the field draft'),
        findsOneWidget,
      );
      expect(find.text('Save changes'), findsNothing);
      session.marker = true;
      session.layoutChanged = null;
      await click(t, find.text('Review changes'));
      expect(
        find.textContaining('Incomplete shared field review'),
        findsOneWidget,
      );
      expect(find.text('Save changes'), findsNothing);
      session.layoutChanged = true;
      session.scope = 'other.py';
      await click(t, find.text('Review changes'));
      expect(
        find.textContaining('Incomplete shared field review'),
        findsOneWidget,
      );
      expect(find.text('Save changes'), findsNothing);
      session.scope = 'activities.py';
      session.stale = true;
      await click(t, find.text('Review changes'));
      await click(t, find.text('Save changes'));
      expect(session.version, 0);
      expect(
        preview(t).blocks.first['form']['fields'][0]['label'],
        'Book title',
      );
      session.version++;
      await click(t, find.text('Edit field'));
      expect(
        find.textContaining('staged field changed on disk'),
        findsOneWidget,
      );
      await click(t, find.bySemanticsLabel('Compare draft with disk'));
      expect(find.textContaining('Book title'), findsWidgets);
      expect(find.textContaining('source-0'), findsNothing);
      await click(t, find.text('Cancel'));
      expect(
        preview(t).blocks.first['form']['fields'][0]['label'],
        'Book title',
      );
    },
  );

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
