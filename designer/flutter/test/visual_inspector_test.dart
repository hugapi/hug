import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_inspector.dart';
import 'package:material_ui/material_ui.dart';

const columns = ['title', 'author', 'timestamp'];
Data activity({Data presentation = const {}}) => {
  'id': 'recent',
  'kind': 'tool',
  'target': 'activities.py:activities',
  'form': {'title': 'Recent activities', 'fields': []},
  'result': {
    'columns': columns,
    'fields': [
      {'name': 'timestamp', 'kind': 'datetime'},
    ],
    'presentation': presentation,
  },
};

class Draft {
  Draft(this.block);
  Data block;
  Data get views => block['result']['presentation'];
  final edits = <Data>[];
  final actions = <String>[];

  Future<void> show(
    WidgetTester tester, {
    double width = 266,
    double scale = 1,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, 760);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery(
            data: MediaQueryData(textScaler: TextScaler.linear(scale)),
            child: StatefulBuilder(
              builder: (context, update) => VisualInspector(
                block: block,
                onChange: (next) => update(() {
                  edits.add(next);
                  block = next;
                }),
                onRemove: () => actions.add('remove'),
                onDuplicate: () => actions.add('duplicate'),
                onEditFunction: () => actions.add('edit'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }
}

Future<void> scroll(WidgetTester tester, Finder where) async {
  if (where.evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      where,
      150,
      scrollable: find.byType(Scrollable).first,
      maxScrolls: 12,
    );
  }
  await tester.ensureVisible(where);
  await tester.pumpAndSettle();
}

Future<void> tap(WidgetTester tester, Finder where) async {
  await scroll(tester, where);
  await tester.pumpAndSettle();
  await tester.tap(where);
  await tester.pumpAndSettle();
}

Future<void> click(WidgetTester t, String what) => tap(t, find.text(what));

void main() {
  testWidgets(
    'A narrow card mapping and wide table preserve the tool and each other',
    (t) async {
      final initial = activity();
      final draft = Draft(initial);
      await draft.show(t);
      expect(draft.edits, isEmpty);
      await click(t, 'Wide');
      await click(t, 'Table');
      expect(draft.views, {
        'wide': {'kind': 'table'},
      });
      await tap(t, find.byTooltip('Move timestamp up'));
      expect(find.text('datetime'), findsOneWidget);
      await click(t, 'Narrow');
      await click(t, 'Cards');
      await click(t, 'Title field');
      await tap(t, find.text('title').last);
      await click(t, 'Subtitle field');
      await tap(t, find.text('author').last);
      expect(draft.views, {
        'wide': {
          'kind': 'table',
          'fields': ['title', 'timestamp', 'author'],
        },
        'narrow': {'kind': 'cards', 'title': 'title', 'subtitle': 'author'},
      });
      expect(draft.block['form'], initial['form']);
      expect(draft.block['target'], initial['target']);
      expect(initial, activity());
      expect(find.byTooltip('Hide title'), findsNothing);
      expect(find.byTooltip('Hide author'), findsNothing);
      await tap(t, find.byTooltip('Reset title'));
      expect(draft.views['narrow'].containsKey('title'), isFalse);
      await click(t, 'Subtitle field');
      await tap(t, find.text('None').last);
      expect(draft.views['narrow'].containsKey('subtitle'), isFalse);
    },
  );

  testWidgets(
    'Explicit automatic is different from inherited and reset follows changed shared view',
    (t) async {
      final draft = Draft(activity());
      await draft.show(t, width: 310);
      await click(t, 'Table');
      await click(t, 'Narrow');
      expect(find.text('Inherited · Shared · Table'), findsOneWidget);
      await click(t, 'Automatic');
      expect(draft.views['narrow'], {'kind': 'auto'});
      await click(t, 'Shared');
      await click(t, 'Cards');
      await click(t, 'Narrow');
      expect(
        find.textContaining('Narrow override · Automatic'),
        findsOneWidget,
      );
      await click(t, 'Reset Narrow');
      expect(draft.views, {
        'shared': {'kind': 'cards'},
      });
      expect(find.text('Inherited · Shared · Cards'), findsOneWidget);
      await click(t, 'Shared');
      await click(t, 'Reset Shared');
      expect(draft.views, isEmpty);
    },
  );

  testWidgets(
    'Keyboard toggles a view, reorders public fields and retains the last one',
    (t) async {
      final draft = Draft(activity());
      await draft.show(t);
      await click(t, 'Table');
      final shift = find.byTooltip('Move title down');
      await scroll(t, shift);
      Focus.of(
        t.element(
          find.descendant(
            of: shift,
            matching: find.byIcon(Icons.arrow_downward),
          ),
        ),
      ).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(draft.views['shared']['fields'], ['author', 'title', 'timestamp']);
      await tap(t, find.byTooltip('Hide author'));
      await tap(t, find.byTooltip('Hide timestamp'));
      expect(draft.views['shared']['fields'], ['title']);
      expect(find.byTooltip('Keep at least one field'), findsOneWidget);
      await click(t, 'timestamp');
      expect(draft.views['shared']['fields'], ['title', 'timestamp']);
      await tap(t, find.byTooltip('Reset fields'));
      expect(draft.views, {
        'shared': {'kind': 'table'},
      });
    },
  );

  testWidgets(
    'Private or missing mappings stay out of controls and reset preserves the other width',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'wide': {'kind': 'table'},
            'narrow': {
              'kind': 'cards',
              'title': '_internal',
              'fields': ['author', '_internal', 'removed'],
            },
          },
        ),
      );
      await draft.show(t);
      await click(t, 'Narrow');
      expect(find.textContaining('no longer fits'), findsOneWidget);
      expect(find.textContaining('_internal'), findsNothing);
      expect(find.textContaining('removed'), findsNothing);
      expect(draft.edits, isEmpty);
      await click(t, 'Reset Narrow');
      expect(draft.views, {
        'wide': {'kind': 'table'},
      });
      await t.drag(find.byType(CustomScrollView), const Offset(0, 1250));
      await t.pumpAndSettle();
      await click(t, 'Edit function');
      await click(t, 'Exclude tool');
      expect(draft.actions, ['edit', 'remove']);
      expect(find.text('Duplicate'), findsNothing);
    },
  );

  testWidgets(
    'Text editing preserves line breaks, a sibling selection replaces its controller',
    (t) async {
      final draft = Draft({
        'kind': 'text',
        'text': 'Read first',
        'id': 'intro',
      });
      await draft.show(t);
      await t.enterText(
        find.byType(TextField).first,
        'Check the time.\nEnter your name.',
      );
      await t.pumpAndSettle();
      expect(draft.block['text'], 'Check the time.\nEnter your name.');
      await click(t, 'Duplicate');
      await click(t, 'Remove');
      expect(draft.actions, ['duplicate', 'remove']);
      draft.block = {'kind': 'heading', 'text': 'Activities', 'id': 'title'};
      await draft.show(t);
      expect(find.text('Activities'), findsOneWidget);
      expect(find.textContaining('Enter your name.'), findsNothing);
    },
  );

  testWidgets(
    'Spacer has a layout label and size controls, but no function editor',
    (t) async {
      final draft = Draft({'kind': 'spacer', 'id': 'gap'});
      await draft.show(t);
      expect(find.byType(TextField), findsOneWidget);
      expect(find.text('Label (optional)'), findsOneWidget);
      expect(find.text('Size & spacing'), findsOneWidget);
      expect(find.text('Edit function'), findsNothing);
      await click(t, 'Duplicate');
      expect(draft.actions, ['duplicate']);
    },
  );

  testWidgets('Field mappings fit large text in the smallest inspector', (
    t,
  ) async {
    final draft = Draft(
      activity(
        presentation: {
          'shared': {'kind': 'cards', 'title': 'title'},
        },
      ),
    );
    await draft.show(t, scale: 2);
    expect(t.takeException(), isNull);
    await t.drag(find.byType(CustomScrollView), const Offset(0, -610));
    await t.pumpAndSettle();
    expect(t.takeException(), isNull);
  });

  testWidgets(
    'Changing only the renderer keeps shared projections and title changes live',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'shared': {
              'kind': 'table',
              'fields': ['author', 'title'],
            },
          },
        ),
      );
      await draft.show(t, width: 300);
      await click(t, 'Narrow');
      await click(t, 'Cards');
      expect(draft.views['narrow'], {'kind': 'cards'});
      expect(find.text('Inherited · Shared · author → title'), findsOneWidget);
      await click(t, 'Title field');
      await tap(t, find.text('title').last);
      expect(draft.views['narrow'], {'kind': 'cards', 'title': 'title'});
      await click(t, 'Shared');
      await tap(t, find.byTooltip('Move author down'));
      await click(t, 'Narrow');
      expect(find.text('Inherited · Shared · title → author'), findsOneWidget);
      await tap(t, find.byTooltip('Move author up'));
      expect(draft.views['narrow']['fields'], ['author', 'title']);
      await tap(t, find.byTooltip('Reset fields'));
      expect(draft.views['narrow'], {'kind': 'cards', 'title': 'title'});
    },
  );

  testWidgets(
    'Field-only overrides include their renderer and keep unrelated shared roles live',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'shared': {'kind': 'list', 'title': 'title'},
          },
        ),
      );
      await draft.show(t);
      await click(t, 'Narrow');
      await tap(t, find.byTooltip('Move author up'));
      expect(draft.views['narrow'], {
        'kind': 'list',
        'fields': ['author', 'title', 'timestamp'],
      });
      await click(t, 'Grid');
      expect(draft.views['narrow']['kind'], 'grid');
      expect(find.text('Grid fields'), findsOneWidget);
      await tap(t, find.byTooltip('Reset kind'));
      expect(draft.views['narrow'], {
        'kind': 'list',
        'fields': ['author', 'title', 'timestamp'],
      });
      await click(t, 'Wide');
      await click(t, 'Subtitle field');
      await tap(t, find.text('author').last);
      expect(draft.views['wide'], {'kind': 'list', 'subtitle': 'author'});
      expect(draft.views['shared'], {'kind': 'list', 'title': 'title'});
    },
  );

  testWidgets(
    'Timeline commits only after choosing an eligible public date and resets cleanly',
    (t) async {
      final draft = Draft(activity());
      await draft.show(t);
      await click(t, 'Timeline');
      expect(find.text('Group entries by date'), findsOneWidget);
      expect(find.text('title'), findsNothing);
      await click(t, 'Cancel');
      expect(draft.edits, isEmpty);
      await click(t, 'Timeline');
      await click(t, 'timestamp');
      expect(draft.edits, hasLength(1));
      expect(draft.views['shared'], {'kind': 'timeline', 'time': 'timestamp'});
      expect(find.text('Date field'), findsOneWidget);
      expect(find.byTooltip('Reset time'), findsNothing);
      await scroll(t, find.byTooltip('Change the date field first'));
      expect(find.byTooltip('Hide timestamp'), findsNothing);
      await click(t, 'Narrow');
      await tap(t, find.byTooltip('Move timestamp up'));
      expect(draft.views['narrow'], {
        'kind': 'timeline',
        'fields': ['title', 'timestamp', 'author'],
      });
      await click(t, 'Cards');
      expect(draft.views['narrow']['kind'], 'cards');
      expect(draft.views['narrow'].containsKey('time'), isFalse);
      await tap(t, find.byTooltip('Reset kind'));
      expect(draft.views['narrow']['kind'], 'timeline');
      await click(t, 'Reset Narrow');
      await click(t, 'Shared');
      await click(t, 'Table');
      expect(draft.views, {
        'shared': {'kind': 'table'},
      });
    },
  );

  testWidgets(
    'Timeline only offers date and datetime types, excluding hidden and title fields',
    (t) async {
      final input = activity(
        presentation: {
          'shared': {'kind': 'cards', 'title': 'timestamp'},
        },
      );
      input['result']['fields'] = [
        {'name': 'title', 'kind': 'str'},
        {'name': 'author', 'kind': 'time'},
        {'name': 'timestamp', 'kind': 'datetime'},
        {'name': '_internal', 'kind': 'date'},
      ];
      final draft = Draft(input);
      await draft.show(t);
      await click(t, 'Timeline');
      expect(find.textContaining('Timeline needs'), findsOneWidget);
      expect(draft.edits, isEmpty);
      await tap(t, find.byTooltip('Reset title'));
      await tap(t, find.byTooltip('Hide timestamp'));
      await click(t, 'Timeline');
      expect(find.text('Group entries by date'), findsNothing);
      expect(draft.views['shared'], {
        'kind': 'cards',
        'fields': ['title', 'author'],
      });
    },
  );

  testWidgets(
    'A local date override can return to the inherited timeline date',
    (t) async {
      final input = activity(
        presentation: {
          'shared': {'kind': 'timeline', 'time': 'timestamp'},
        },
      );
      input['result']['columns'] = [...columns, 'day'];
      (input['result']['fields'] as List).add({'name': 'day', 'kind': 'date'});
      final draft = Draft(input);
      await draft.show(t, width: 310);
      await click(t, 'Wide');
      await click(t, 'Date field');
      await tap(t, find.text('day').last);
      expect(draft.views['wide'], {'kind': 'timeline', 'time': 'day'});
      await tap(t, find.byTooltip('Reset time'));
      expect(draft.views['wide'], {'kind': 'timeline'});
      expect(find.text('Inherited · Shared · timestamp'), findsOneWidget);
    },
  );
  testWidgets('Calendar and local selection require a reviewed public role', (
    t,
  ) async {
    final draft = Draft(activity());
    await draft.show(t);
    await click(t, 'Calendar');
    await click(t, 'timestamp');
    expect(draft.views['shared'], {'kind': 'calendar', 'time': 'timestamp'});
    await click(t, 'Selection');
    await tap(t, find.text('title').last);
    expect(draft.views['shared'], {'kind': 'selection', 'title': 'title'});
    await click(t, 'JSON');
    expect(draft.views['shared']['kind'], 'json');
    expect(find.textContaining('displayed text'), findsOneWidget);
  });
  testWidgets('Chart accepts a numeric role and summary can reuse it', (
    t,
  ) async {
    final source = activity();
    source['result']['fields'] = <Data>[
      {'name': 'minutes', 'kind': 'int'},
    ];
    source['result']['columns'] = ['minutes', 'title'];
    final draft = Draft(source);
    await draft.show(t);
    await click(t, 'Chart');
    expect(find.text('Choose a numeric field'), findsOneWidget);
    await click(t, 'minutes');
    expect(draft.views['shared'], {'kind': 'chart', 'metric': 'minutes'});
    await click(t, 'Summary');
    expect(draft.views['shared'], {'kind': 'summary', 'metric': 'minutes'});
    await tap(t, find.byTooltip('Reset metric'));
    expect(draft.views['shared'], {'kind': 'summary'});
  });
}
