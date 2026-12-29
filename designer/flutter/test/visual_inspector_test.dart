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
    bool removable = true,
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
                onRemove: removable ? () => actions.add('remove') : null,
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
    'Overlapping targets can override separate properties but never the same one',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'targets': {
              'web': {'kind': 'cards'},
            },
          },
        ),
      );
      await draft.show(t);
      await click(t, 'Narrow');
      await click(t, 'Search this page');
      expect(draft.views['narrow'], {'search': true});
      await click(t, 'Table');
      expect(find.textContaining('already sets kind'), findsOneWidget);
      expect(draft.views['narrow'], {'search': true});
      expect(draft.views['targets']['web'], {'kind': 'cards'});
      await tap(t, find.byTooltip('Reset search'));
      expect(draft.views['narrow'], isNull);
    },
  );

  testWidgets('Search inherits until disabled for one width and reset', (
    t,
  ) async {
    final draft = Draft(activity());
    await draft.show(t);
    await click(t, 'Search this page');
    expect(draft.views['shared']['search'], true);
    await click(t, 'Narrow');
    await click(t, 'Search this page');
    expect(draft.views['narrow']['search'], false);
    expect(draft.views['shared']['search'], true);
    await tap(t, find.byTooltip('Reset search'));
    expect(draft.views['narrow']?['search'], isNull);
    expect(draft.views['shared']['search'], true);
  });

  testWidgets('Table releases local Card roles while List retains them', (
    t,
  ) async {
    final draft = Draft(
      activity(
        presentation: {
          'shared': {'kind': 'cards', 'title': 'title', 'subtitle': 'author'},
        },
      ),
    );
    await draft.show(t);
    await click(t, 'List');
    expect(draft.views['shared']['subtitle'], 'author');
    await click(t, 'Table');
    expect(draft.views['shared'], {'kind': 'table'});
    await tap(t, find.byTooltip('Hide author'));
    expect(draft.views['shared']['fields'], ['title', 'timestamp']);
  });
  testWidgets('Inherited card roles remain visible as constraints on a table', (
    t,
  ) async {
    final draft = Draft(
      activity(
        presentation: {
          'shared': {'kind': 'cards', 'title': 'title', 'subtitle': 'author'},
        },
      ),
    );
    await draft.show(t);
    await click(t, 'Wide');
    await click(t, 'Table');
    expect(
      find.textContaining('subtitle field author comes from Shared'),
      findsOneWidget,
    );
    expect(find.byTooltip('Hide author'), findsNothing);
    expect(draft.views['shared']['subtitle'], 'author');
  });

  testWidgets('Renderer and width overlay only their own result mapping', (
    t,
  ) async {
    final draft = Draft(activity());
    await draft.show(t);
    await click(t, 'Narrow');
    await click(t, 'Cards');
    await click(t, 'Result target');
    await tap(t, find.byKey(const ValueKey('result:Renderer:narrow')));
    await tap(t, find.text('Web').last);
    await click(t, 'Table');
    expect(draft.views, {
      'narrow': {'kind': 'cards'},
      'targets': {
        'web+narrow': {'kind': 'table'},
      },
    });
    await click(t, 'Reset Web + Narrow');
    expect(draft.views, {
      'narrow': {'kind': 'cards'},
    });
  });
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

  testWidgets('Automatic keeps inherited fields visible and editable', (
    t,
  ) async {
    final draft = Draft(activity());
    await draft.show(t);
    await click(t, 'Cards');
    await tap(t, find.byTooltip('Hide author'));
    await click(t, 'Narrow');
    await click(t, 'Automatic');
    expect(find.textContaining('Showing 2 of 3 public fields'), findsOneWidget);
    await tap(t, find.byTooltip('Move timestamp up'));
    expect(draft.views['narrow']['fields'], ['timestamp', 'title']);
    await click(t, 'author');
    expect(draft.views['narrow']['fields'], ['timestamp', 'title', 'author']);
    expect(draft.views['shared']['fields'], ['title', 'timestamp']);
    await tap(t, find.byTooltip('Reset fields'));
    expect(draft.views['narrow'], {'kind': 'auto'});
    expect(find.textContaining('Showing 2 of 3 public fields'), findsOneWidget);
  });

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
    'Field-only overrides inherit the renderer across explicit choices and reset',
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
        'fields': ['author', 'title', 'timestamp'],
      });
      await click(t, 'Grid');
      expect(draft.views['narrow']['kind'], 'grid');
      expect(find.text('Grid fields'), findsOneWidget);
      await tap(t, find.byTooltip('Reset kind'));
      expect(draft.views['narrow'], {
        'fields': ['author', 'title', 'timestamp'],
      });
      await click(t, 'Wide');
      await click(t, 'Subtitle field');
      await tap(t, find.text('author').last);
      expect(draft.views['wide'], {'subtitle': 'author'});
      await click(t, 'Shared');
      await click(t, 'Cards');
      await click(t, 'Narrow');
      expect(find.text('Inherited · Shared · Cards'), findsOneWidget);
      expect(draft.views['narrow']['fields'], ['author', 'title', 'timestamp']);
      expect(draft.views['narrow'].containsKey('kind'), isFalse);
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
        'fields': ['title', 'timestamp', 'author'],
      });
      await click(t, 'Cards');
      expect(draft.views['narrow']['kind'], 'cards');
      expect(draft.views['narrow'].containsKey('time'), isFalse);
      await tap(t, find.byTooltip('Reset kind'));
      expect(draft.views['narrow'].containsKey('kind'), isFalse);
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
      expect(draft.views['wide'], {'time': 'day'});
      await tap(t, find.byTooltip('Reset time'));
      expect(draft.views['wide'], isNull);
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
  testWidgets(
    'Number display inherits, overrides, clears and resets at one width',
    (t) async {
      final input = activity();
      input['result']['columns'] = ['title', 'amount', '_internal'];
      input['result']['fields'] = [
        {'name': 'amount', 'kind': 'float'},
        {'name': '_internal', 'kind': 'int'},
      ];
      final draft = Draft(input);
      await draft.show(t);
      expect(find.text('Decimal places · title'), findsNothing);
      expect(find.textContaining('_internal'), findsNothing);
      Future<void> setPlaces(String choice) async {
        await click(t, 'Decimal places · amount');
        await tap(t, find.text(choice).last);
      }

      await setPlaces('2');
      expect(draft.views['shared'], {
        'decimals': {'amount': 2},
      });
      await tap(t, find.byTooltip('Choose Original for amount first'));
      expect(find.byTooltip('Hide amount'), findsNothing);
      await click(t, 'Narrow');
      await setPlaces('0');
      expect(draft.views['narrow']['decimals'], {'amount': 0});
      await setPlaces('Original');
      expect(draft.views['narrow']['decimals'], isEmpty);
      await tap(t, find.byTooltip('Reset decimals'));
      expect(draft.views['narrow'], isNull);
      await setPlaces('6');
      await click(t, 'Summary');
      expect(draft.views['narrow'], {'kind': 'summary'});
      expect(find.text('Decimal places · amount'), findsNothing);
      expect(draft.views['shared']['decimals'], {'amount': 2});
    },
  );
  testWidgets(
    'Stale decimal mappings omit private names and can be removed alone',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'shared': {
              'kind': 'list',
              'search': true,
              'decimals': {'_secret': 1},
            },
          },
        ),
      );
      await draft.show(t);
      expect(find.textContaining('_secret'), findsNothing);
      await click(t, 'Use original numbers');
      expect(draft.views['shared'], {'kind': 'list', 'search': true});
    },
  );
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
    expect(find.textContaining('Drag or use the arrows'), findsNothing);
    await click(t, 'Summary');
    expect(find.textContaining('Drag or use the arrows'), findsNothing);
    expect(draft.views['shared'], {'kind': 'summary', 'metric': 'minutes'});
    await tap(t, find.byTooltip('Reset metric'));
    expect(draft.views['shared'], {'kind': 'summary'});
  });
  testWidgets(
    'Clock mapping is explicit, public and atomic even on Automatic',
    (t) async {
      final input = activity();
      input['result']['columns'] = [...columns, 'day', '_secret'];
      (input['result']['fields'] as List).addAll(<Map<String, String>>[
        {'name': 'day', 'kind': 'date'},
        {'name': '_secret', 'kind': 'datetime'},
      ]);
      final draft = Draft(input);
      await draft.show(t);
      await click(t, 'Absolute');
      await tap(t, find.text('Relative').last);
      expect(find.text('Choose a clock field'), findsOneWidget);
      expect(find.text('_secret'), findsNothing);
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('day'),
        ),
        findsNothing,
      );
      await click(t, 'Cancel');
      expect(draft.edits, isEmpty);
      await click(t, 'Absolute');
      await tap(t, find.text('Relative').last);
      await tap(
        t,
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('timestamp'),
        ),
      );
      expect(draft.edits, hasLength(1));
      expect(draft.views['shared'], {'clock': 'relative', 'time': 'timestamp'});
      expect(find.text('Clock field'), findsOneWidget);
      expect(
        find.textContaining('without a time zone stay unchanged'),
        findsOneWidget,
      );
      await click(t, 'Table');
      await scroll(t, find.byTooltip('Change the clock field first'));
      expect(find.byTooltip('Hide timestamp'), findsNothing);
      await tap(t, find.byTooltip('Reset clock'));
      expect(draft.views['shared'], {'kind': 'table'});
      await tap(t, find.byTooltip('Hide timestamp'));
      expect(find.textContaining('A live clock needs'), findsOneWidget);
    },
  );

  testWidgets(
    'An inherited live clock can be overridden, masked and restored',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'shared': {
              'kind': 'cards',
              'clock': 'elapsed',
              'time': 'timestamp',
            },
          },
        ),
      );
      await draft.show(t);
      await click(t, 'Narrow');
      await click(t, 'Elapsed');
      await tap(t, find.text('Upcoming').last);
      expect(draft.views['narrow'], {'clock': 'upcoming'});
      await tap(t, find.byTooltip('Reset clock'));
      expect(draft.views['narrow'], isNull);
      await click(t, 'Elapsed');
      await tap(t, find.text('Absolute').last);
      expect(draft.views['narrow'], {'clock': 'absolute'});
      await tap(t, find.byTooltip('Reset clock'));
      await click(t, 'Calendar');
      expect(draft.views['narrow'], {'kind': 'calendar', 'clock': 'absolute'});
      await click(t, 'JSON');
      expect(draft.views['narrow'], {'kind': 'json', 'clock': 'absolute'});
      await click(t, 'Reset Narrow');
      expect(draft.views, {
        'shared': {'kind': 'cards', 'clock': 'elapsed', 'time': 'timestamp'},
      });
    },
  );

  testWidgets('Timeline and clock share a datetime, never a date or title', (
    t,
  ) async {
    final input = activity(
      presentation: {
        'shared': {'kind': 'timeline', 'time': 'day'},
      },
    );
    input['result']['columns'] = [...columns, 'day', 'due'];
    (input['result']['fields'] as List).addAll(<Map<String, String>>[
      {'name': 'day', 'kind': 'date'},
      {'name': 'due', 'kind': 'datetime'},
    ]);
    final draft = Draft(input);
    await draft.show(t);
    await click(t, 'Wide');
    await click(t, 'Absolute');
    await tap(t, find.text('Upcoming').last);
    final dialog = find.byType(AlertDialog);
    expect(
      find.descendant(of: dialog, matching: find.text('day')),
      findsNothing,
    );
    await tap(t, find.descendant(of: dialog, matching: find.text('due')));
    expect(draft.views['wide'], {'time': 'due', 'clock': 'upcoming'});
    expect(find.byTooltip('Reset time'), findsNothing);
    await click(t, 'Date field');
    await tap(t, find.text('timestamp').last);
    expect(draft.views['wide']['time'], 'timestamp');
    await click(t, 'Cards');
    expect(draft.views['wide']['time'], 'timestamp');
    await tap(t, find.byTooltip('Reset clock'));
    expect(draft.views['wide'], {'kind': 'cards'});
  });

  testWidgets(
    'An incompatible inherited clock can be disabled without deleting other work',
    (t) async {
      final draft = Draft(
        activity(
          presentation: {
            'shared': {
              'kind': 'list',
              'clock': 'relative',
              'time': 'timestamp',
            },
            'narrow': {
              'kind': 'list',
              'fields': ['author', 'title'],
            },
          },
        ),
      );
      await draft.show(t);
      await click(t, 'Narrow');
      await click(t, 'Use absolute time');
      expect(draft.views['narrow'], {
        'kind': 'list',
        'fields': ['author', 'title'],
        'clock': 'absolute',
      });
      expect(find.textContaining('no longer fits'), findsNothing);
    },
  );
  testWidgets(
    'Custom requires a public title and can reuse a field as a badge and group',
    (t) async {
      final draft = Draft(activity());
      await draft.show(t);
      await click(t, 'Custom');
      await click(t, 'Cancel');
      expect(draft.edits, isEmpty);
      await click(t, 'Custom');
      await tap(t, find.text('title').last);
      expect(draft.views['shared'], {'kind': 'custom', 'title': 'title'});
      expect(find.byTooltip('Reset title'), findsNothing);
      Future<void> choose(String label, String value) async {
        await click(t, label);
        await tap(t, find.text(value).last);
      }

      await choose('Subtitle field', 'timestamp');
      await choose('Badge field', 'author');
      await choose('Group by', 'author');
      await choose('Icon', 'Task');
      await choose('Title format', 'Uppercase');
      await choose('Companion view', 'Table');
      expect(draft.views['shared'], {
        'kind': 'custom',
        'title': 'title',
        'subtitle': 'timestamp',
        'group': 'author',
        'badge': 'author',
        'icon': 'task',
        'format': 'uppercase',
        'companion': 'table',
      });
      await scroll(t, find.byTooltip('Change the badge field first'));
      expect(find.byTooltip('Hide author'), findsNothing);
      await tap(t, find.byTooltip('Reset badge'));
      await scroll(t, find.byTooltip('Change the grouping field first'));
      await click(t, 'List');
      expect(draft.views['shared'], {
        'kind': 'list',
        'title': 'title',
        'subtitle': 'timestamp',
      });
    },
  );

  testWidgets(
    'Reuse view copies the effective mapping, preserves origin, and cancels cleanly',
    (t) async {
      final input = activity(
        presentation: {
          'shared': {
            'kind': 'custom',
            'title': 'title',
            'badge': 'author',
            'icon': 'event',
            'fields': ['title', 'author'],
          },
          'narrow': {'kind': 'custom', 'format': 'lowercase'},
          'wide': {'kind': 'table'},
        },
      );
      final draft = Draft(input);
      await draft.show(t, width: 310);
      await click(t, 'Narrow');
      await click(t, 'Reuse view');
      await click(t, 'Cancel');
      expect(draft.edits, isEmpty);
      await click(t, 'Reuse view');
      await click(t, 'Copy to Wide');
      expect(draft.edits, hasLength(1));
      expect(draft.views['wide'], {
        'kind': 'custom',
        'title': 'title',
        'badge': 'author',
        'icon': 'event',
        'fields': ['title', 'author'],
        'format': 'lowercase',
      });
      await tap(t, find.byTooltip('Reset format'));
      expect(draft.views['wide'].containsKey('format'), isFalse);
      expect(draft.views['narrow'], {'kind': 'custom', 'format': 'lowercase'});
      expect(draft.views['shared']['icon'], 'event');
      await click(t, 'Cards');
      expect(draft.views['wide'].containsKey('icon'), isFalse);
      expect(draft.views['wide'].containsKey('badge'), isFalse);
      await tap(t, find.byTooltip('Hide author'));
      await click(t, 'Custom');
      expect(draft.views['wide']['kind'], 'cards');
      expect(find.textContaining('Restore the shared badge'), findsOneWidget);
    },
  );

  testWidgets('A stale private badge stays unavailable until reset', (t) async {
    final draft = Draft(
      activity(
        presentation: {
          'shared': {'kind': 'custom', 'title': 'title', 'badge': '_private'},
        },
      ),
    );
    await draft.show(t);
    expect(find.textContaining('_private'), findsNothing);
    expect(find.text('Badge field'), findsNothing);
    await click(t, 'Reset Shared');
    expect(draft.views, isEmpty);
  });
  testWidgets('Custom clears incompatible live clock properties when reused', (
    t,
  ) async {
    final draft = Draft(
      activity(
        presentation: {
          'shared': {'kind': 'table', 'clock': 'elapsed', 'time': 'timestamp'},
        },
      ),
    );
    await draft.show(t);
    await click(t, 'Wide');
    await click(t, 'Custom');
    await tap(t, find.text('author').last);
    expect(draft.views['wide'], {
      'kind': 'custom',
      'title': 'author',
      'clock': 'absolute',
    });
    await click(t, 'Reuse view');
    await click(t, 'Copy to Narrow');
    expect(draft.views['narrow'], draft.views['wide']);
    await click(t, 'Reuse view');
    await click(t, 'Copy to Shared');
    expect(draft.views['shared'], {'kind': 'custom', 'title': 'author'});
  });

  testWidgets(
    'Linked placements identify themselves and their source can disable ungroup',
    (t) async {
      final source = Draft({
        'id': 'source',
        'kind': 'group',
        'children': [
          {'id': 'heading', 'kind': 'heading', 'text': 'Welcome'},
        ],
      });
      await source.show(t, removable: false);
      await click(t, 'Ungroup');
      expect(source.actions, isEmpty);
      final linked = Draft({
        'id': 'another',
        'kind': 'reuse',
        'target': 'source',
      });
      await linked.show(t);
      expect(find.text('Linked group'), findsOneWidget);
      await click(t, 'Remove');
      expect(linked.actions, ['remove']);
    },
  );
  Data interval(Data presentation) {
    final block = activity(presentation: presentation);
    block['result']['columns'] = [...columns, 'day', 'done', 'checked'];
    (block['result']['fields'] as List).addAll(<Map<String, String>>[
      {'name': 'day', 'kind': 'date'},
      {'name': 'done', 'kind': 'datetime'},
      {'name': 'checked', 'kind': 'datetime'},
      {'name': '_internal', 'kind': 'datetime'},
    ]);
    return block;
  }

  testWidgets('Elapsed optionally ends at a second visible datetime', (
    t,
  ) async {
    final draft = Draft(
      interval({
        'shared': {'kind': 'cards', 'title': 'checked'},
      }),
    );
    await draft.show(t);
    await click(t, 'Absolute');
    await tap(t, find.text('Elapsed').last);
    final dialog = find.byType(AlertDialog);
    expect(
      find.descendant(of: dialog, matching: find.text('checked')),
      findsNothing,
    );
    await tap(t, find.descendant(of: dialog, matching: find.text('timestamp')));
    expect(draft.views['shared'].containsKey('end'), isFalse);
    final menu = t.widget<DropdownButton<String>>(
      find.descendant(
        of: find.ancestor(
          of: find.text('End field'),
          matching: find.byType(DropdownButtonFormField<String>),
        ),
        matching: find.byType(DropdownButton<String>),
      ),
    );
    expect(menu.items!.map((item) => item.value), ['', 'done']);
    await click(t, 'End field');
    await tap(t, find.text('done').last);
    expect(draft.views['shared'], {
      'kind': 'cards',
      'title': 'checked',
      'clock': 'elapsed',
      'time': 'timestamp',
      'end': 'done',
    });
    await scroll(t, find.byTooltip('Change the end field first'));
    expect(find.byTooltip('Hide done'), findsNothing);
    await tap(t, find.byTooltip('Reset end'));
    expect(draft.views['shared'].containsKey('end'), isFalse);
    await click(t, 'End field');
    await tap(t, find.text('done').last);
    await click(t, 'Elapsed');
    await tap(t, find.text('Upcoming').last);
    expect(draft.views['shared'], {
      'kind': 'cards',
      'title': 'checked',
      'clock': 'upcoming',
      'time': 'timestamp',
    });
    expect(find.text('End field'), findsNothing);
  });
  testWidgets(
    'End inheritance and renderer switches never publish stale local roles',
    (t) async {
      final shared = {
        'kind': 'table',
        'clock': 'elapsed',
        'time': 'timestamp',
        'end': 'done',
      };
      final draft = Draft(interval({'shared': shared}));
      await draft.show(t);
      await click(t, 'Narrow');
      await click(t, 'End field');
      await tap(t, find.text('checked').last);
      expect(draft.views['narrow'], {'end': 'checked'});
      await tap(t, find.byTooltip('Reset end'));
      expect(draft.views['narrow'], isNull);
      expect(find.text('Inherited · Shared · done'), findsOneWidget);
      await click(t, 'End field');
      await tap(t, find.text('checked').last);
      await click(t, 'JSON');
      expect(draft.views['narrow'], {'kind': 'json', 'clock': 'absolute'});
      expect(draft.views['shared'], shared);
    },
  );
  testWidgets(
    'Stale endpoints are repairable without disclosing private names',
    (t) async {
      final draft = Draft(
        interval({
          'shared': {
            'kind': 'table',
            'clock': 'elapsed',
            'time': 'timestamp',
            'end': '_internal',
          },
        }),
      );
      await draft.show(t);
      expect(find.textContaining('_internal'), findsNothing);
      await click(t, 'Use absolute time');
      expect(draft.views['shared'], {'kind': 'table', 'clock': 'absolute'});
    },
  );
}
