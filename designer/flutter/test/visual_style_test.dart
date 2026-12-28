import 'dart:ui' show Tristate;

import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart' show hugTheme;
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_block.dart';
import 'package:hug_studio_flutter/visual_style.dart';
import 'package:hug_studio_flutter/visual_sources.dart';
import 'package:material_ui/material_ui.dart';

class Panel {
  Panel(
    this.t, {
    this.input,
    this.originalStyle,
    this.block,
    this.rules = const {},
    this.ancestors = const [],
  });
  final WidgetTester t;
  Data? block, input, originalStyle;
  Data rules;
  List<Data> ancestors;
  int writes = 0;
  late StateSetter redraw;

  Finder field(String name) => find.byKey(ValueKey('style:$name'));

  Future<void> show({double width = 280, double scale = 1}) async {
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery.withClampedTextScaling(
            minScaleFactor: scale,
            maxScaleFactor: scale,
            child: SingleChildScrollView(
              child: SizedBox(
                width: width,
                child: StatefulBuilder(
                  builder: (_, update) {
                    redraw = update;
                    return VisualStyle(
                      scope: 'Shipping',
                      block: block,
                      input: input,
                      originalStyle: originalStyle,
                      onBlock: (next) => update(() => block = next),
                      ancestors: ancestors,
                      rules: rules,
                      onChange: (updated) => update(() {
                        rules = updated;
                        writes++;
                      }),
                    );
                  },
                ),
              ),
            ),
          ),
        ),
      ),
    );
    await tap(find.text(input == null ? 'Style' : 'Field style'));
  }

  Future<void> tap(Finder what) async {
    await t.ensureVisible(what);
    await t.pumpAndSettle();
    await t.tap(what);
    await t.pumpAndSettle();
  }

  Future<void> choose(String label, String value) async {
    await tap(field(label));
    await tap(find.text(value).last);
  }
}

void main() {
  testWidgets(
    'Target order moves named items, preserves excluded slots and resets only order',
    (t) async {
      final panel = Panel(
        t,
        block: {
          'kind': 'row',
          'id': 'rack',
          'children': [
            {'kind': 'heading', 'id': 'first', 'text': 'Tools'},
            {'kind': 'heading', 'id': 'second', 'text': 'Tools'},
          ],
          'variants': {
            'narrow': {
              'layout': 'column',
              'order': ['first', 'hidden', 'second'],
            },
          },
        },
      );
      await panel.show();
      expect(
        find.textContaining('Shared styles apply to all platforms'),
        findsOneWidget,
      );
      await panel.tap(find.text('Target filters'));
      await panel.choose('Width', 'Narrow');
      expect(find.textContaining('Override · Narrow'), findsOneWidget);
      for (final action in ['Cancel', 'Apply order']) {
        await panel.tap(find.text('Arrange items'));
        await panel.tap(find.byTooltip('Move Tools (second) earlier'));
        await panel.tap(find.text(action));
        expect(
          panel.block!['variants']['narrow']['order'],
          action == 'Cancel'
              ? ['first', 'hidden', 'second']
              : ['second', 'hidden', 'first'],
        );
      }
      await panel.tap(find.byTooltip('Reset target Reading order'));
      expect(panel.block!['variants'], {
        'narrow': {'layout': 'column'},
      });
    },
  );
  testWidgets('Shared layout follows the inspector spacing guidance', (
    t,
  ) async {
    Future<void> check(
      double? spacing,
      int? gap,
      double across,
      double down,
    ) async {
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugVisualBlock(
              node: {
                'kind': 'grid',
                if (gap != null) 'gap': gap,
                'children': <Data>[
                  for (final name in ['one', 'two', 'three'])
                    {'kind': 'tool', 'id': name},
                ],
              },
              render: (node) =>
                  SizedBox(key: ValueKey('cell-${node['id']}'), height: 30),
              spacing: spacing,
            ),
          ),
        ),
      );
      Rect cell(String id) => t.getRect(find.byKey(ValueKey('cell-$id')));
      expect(cell('two').left - cell('one').right, across);
      expect(cell('three').top - cell('one').bottom, down);
    }

    await check(null, null, 20, 18);
    await check(18, null, 18, 18);
    await check(18, 0, 0, 0);
    await check(null, null, 20, 18);
  });

  testWidgets('Reset restores automatic directional gaps, not uniform 18 px', (
    t,
  ) async {
    final panel = Panel(t);
    await panel.show();
    final guide = find.textContaining(
      '20 px between columns and 18 px between rows',
    );
    expect(guide, findsOneWidget);
    expect(find.text('Inherits By direction from Automatic'), findsOneWidget);
    await panel.choose('spacing', '18 px');
    expect(panel.rules, {
      'shared': {'spacing': 18},
    });
    expect(guide, findsNothing);
    await panel.tap(find.byTooltip('Reset spacing'));
    expect(panel.rules, isEmpty);
    expect(guide, findsOneWidget);
  });

  testWidgets(
    'Automatic corners keep role defaults until explicitly overridden',
    (t) async {
      final panel = Panel(t);
      await panel.show();
      for (final mode in Brightness.values) {
        final theme = hugTheme(mode);
        final card = theme.cardTheme.shape! as RoundedRectangleBorder;
        final input = theme.inputDecorationTheme.border! as OutlineInputBorder;
        final button =
            theme.filledButtonTheme.style!.shape!.resolve({})!
                as RoundedRectangleBorder;
        expect(card.borderRadius, BorderRadius.circular(18));
        expect(input.borderRadius, BorderRadius.circular(10));
        expect(button.borderRadius, BorderRadius.circular(10));
      }
      const defaults = 'Cards use 18 px. Inputs and filled buttons use 10 px.';
      expect(find.text(defaults), findsOneWidget);
      expect(find.text('Inherits 12 px from Automatic'), findsNothing);
      expect(find.text('Inherits By control from Automatic'), findsOneWidget);
      await panel.choose('radius', '12 px');
      expect(panel.rules, {
        'shared': {'radius': 12},
      });
      await panel.tap(find.byTooltip('Reset corner radius'));
      expect(panel.rules, isEmpty);
      expect(find.text(defaults), findsOneWidget);
      await panel.choose('radius', 'Custom corner radius');
      expect(
        t.widget<TextField>(find.byType(TextField)).controller!.text,
        isEmpty,
      );
      await panel.tap(find.text('Cancel'));
      expect(panel.writes, 2);
    },
  );

  testWidgets(
    'Copy resets reveal the original selector before less specific local styles',
    (t) async {
      final panel = Panel(
        t,
        originalStyle: {
          'scope': 'Original',
          'rules': {
            'shared': {'scale': 125},
            'narrow': {'scale': 150},
          },
        },
        rules: {
          'shared': {'scale': 110},
        },
      );
      await panel.show();
      expect(
        find.textContaining('Inherits 125% from Original · Shared'),
        findsOneWidget,
      );
      await panel.choose('Style target', 'Narrow');
      expect(
        find.textContaining('Inherits 150% from Original · Narrow'),
        findsOneWidget,
      );
      await panel.choose('scale', '175%');
      expect(panel.rules['narrow'], {'scale': 175});
      expect(find.bySemanticsLabel('Reset text size'), findsOneWidget);
      await panel.tap(find.byTooltip('Reset text size'));
      expect(panel.rules, {
        'shared': {'scale': 110},
      });
      expect(
        find.textContaining('Inherits 150% from Original · Narrow'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'An inherited strong focus outline can be reset after trying error states',
    (t) async {
      final panel = Panel(
        t,
        ancestors: [
          {
            'scope': 'Project',
            'rules': {
              'shared': {'interaction': 'strong'},
            },
          },
        ],
      );
      await panel.show();
      await panel.tap(find.text('Try outlines'));
      await panel.tap(find.text('Show example error'));
      expect(find.text('Example error'), findsOneWidget);
      expect(panel.writes, 0);
      await panel.choose('interaction', 'Standard');
      expect(panel.rules, {
        'shared': {'interaction': 'standard'},
      });
      await panel.tap(find.byTooltip('Reset interaction outlines'));
      expect(panel.rules, isEmpty);
      expect(
        find.textContaining('Inherits Strong from Project'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'Automatic emphasis follows the role and is never written as a token',
    (t) async {
      final panel = Panel(t);
      await panel.show();
      await panel.choose('emphasis', 'By role');
      expect(panel.writes, 0);
      await panel.choose('emphasis', 'Normal');
      expect(panel.rules, {
        'shared': {'emphasis': 'normal'},
      });
      await panel.tap(find.byTooltip('Reset emphasis'));
      expect(panel.rules, isEmpty);
      expect(find.text('Inherits By role from Automatic'), findsOneWidget);
    },
  );

  testWidgets('Narrow arrangement inherits the flow and resets independently', (
    t,
  ) async {
    final panel = Panel(
      t,
      block: {
        'id': 'tools',
        'kind': 'row',
        'wrap': false,
        'variants': {
          'narrow': {'gap': 4},
        },
      },
    );
    await panel.show();
    await panel.tap(find.text('Target filters'));
    await panel.choose('Width', 'Narrow');
    await panel.tap(find.byKey(const ValueKey('variant:layout')));
    await panel.tap(find.text('Column').last);
    expect(panel.block!['variants'], {
      'narrow': {'gap': 4, 'layout': 'column'},
    });
    expect(find.text('Applies when this layout is a row.'), findsOneWidget);
    SourceTrace trace(String width) =>
        placementSources(panel.block!, {width})['layout']!;
    expect(trace('wide').current.value, 'row');
    expect(trace('narrow').current.value, 'column');
    expect(trace('narrow').inherited!.value, 'row');
    panel.redraw(
      () => panel.block = {...panel.block!, 'kind': 'grid'}..remove('wrap'),
    );
    await t.pumpAndSettle();
    expect(find.text('Override · Inherits Grid from Shared'), findsOneWidget);
    expect(trace('narrow').current.value, 'column');
    await panel.tap(find.byTooltip('Reset target Arrangement'));
    expect(trace('narrow').current.value, 'grid');
    expect(panel.block!['variants'], {
      'narrow': {'gap': 4},
    });
  });
  testWidgets(
    'Arrangement names the tied target and leaves the choice unavailable',
    (t) async {
      final panel = Panel(
        t,
        block: {
          'kind': 'grid',
          'variants': {
            'web': {'layout': 'row'},
          },
        },
      );
      await panel.show();
      await panel.tap(find.text('Target filters'));
      await panel.choose('Width', 'Narrow');
      expect(
        find.text('Web already supplies this property at equal specificity.'),
        findsOneWidget,
      );
      expect(find.byKey(const ValueKey('variant:layout')), findsNothing);
      await panel.choose('Renderer', 'Web');
      expect(find.byKey(const ValueKey('variant:layout')), findsOneWidget);
      expect(find.text('Inherits Row from Web'), findsOneWidget);
    },
  );

  testWidgets('Target axis replaces both limits and resets independently', (
    t,
  ) async {
    final panel = Panel(
      t,
      block: {'kind': 'column', 'min_width': 340, 'max_width': 440},
    );
    await panel.show();
    await panel.tap(find.text('Target filters'));
    await panel.choose('Width', 'Narrow');
    final width = find.byKey(const ValueKey('variant:width'));
    expect(find.text('Target width · 340 – 440 px'), findsOneWidget);
    await panel.tap(width);
    await panel.tap(find.text('Fixed').last);
    await t.enterText(find.byType(TextFormField).last, '296');
    await panel.tap(find.text('Apply'));
    dynamic current() => panel.block!['variants']['narrow']['width'];
    expect(current(), 296);
    await panel.tap(width);
    await panel.tap(find.text('Range').last);
    await panel.tap(find.text('Apply'));
    expect(find.text('Set at least one limit.'), findsOneWidget);
    await t.enterText(find.byKey(const ValueKey('Maximum')), '310');
    await panel.tap(find.text('Apply'));
    expect(current(), {'max': 310});
    await panel.tap(width);
    await panel.tap(find.widgetWithText(TextButton, 'Automatic').last);
    await panel.tap(find.text('Apply'));
    expect(current(), 'auto');
    await panel.tap(find.byTooltip('Reset target width'));
    expect(panel.block, {'kind': 'column', 'min_width': 340, 'max_width': 440});
  });

  testWidgets('Only independent forms offer target visibility', (t) async {
    final panel = Panel(t, block: {'kind': 'tool', 'id': 'manual'});
    await panel.show();
    await panel.tap(find.text('Target filters'));
    await panel.choose('Width', 'Narrow');
    expect(find.text('Show on target'), findsNothing);
    panel.redraw(() => panel.block!['manual_visibility'] = true);
    await t.pumpAndSettle();
    await panel.tap(find.text('Visible'));
    expect(panel.block!['variants']['narrow']['visible'], false);
    await panel.tap(find.byTooltip('Reset target Show on target'));
    expect(panel.block!.containsKey('variants'), isFalse);
  });
  testWidgets(
    'A field target changes just one presentation and resets without losing siblings',
    (t) async {
      final panel = Panel(
        t,
        block: {
          'kind': 'tool',
          'id': 'editor',
          'inputs': {
            'by': {
              'web': {'label': 'Name'},
            },
          },
        },
        input: {'name': 'title', 'control': 'text', 'label': 'Project name'},
      );
      await panel.show();
      await panel.tap(find.text('Target filters'));
      await panel.choose('Width', 'Narrow');
      expect(find.text('Show on target'), findsNothing);
      await panel.tap(find.byKey(const ValueKey('variant:label')));
      await t.enterText(find.byType(TextFormField).last, 'Task');
      await panel.tap(find.text('Apply'));
      expect(panel.block!['inputs']['title'], {
        'narrow': {'label': 'Task'},
      });
      await panel.tap(find.text('Reset field for target'));
      expect(panel.block!['inputs'], {
        'by': {
          'web': {'label': 'Name'},
        },
      });
      expect(panel.writes, 0);
    },
  );
  testWidgets('A narrow heading override resets to edited shared content', (
    t,
  ) async {
    final panel = Panel(
      t,
      block: {'kind': 'heading', 'id': 'hello', 'text': 'Our workshop'},
    );
    await panel.show();
    await panel.tap(find.text('Target filters'));
    await panel.choose('Width', 'Narrow');
    await panel.tap(find.text('Visible'));
    expect(panel.block!['variants'], {
      'narrow': {'visible': false},
    });
    await panel.tap(find.byTooltip('Reset target Show on target'));
    expect(panel.block!.containsKey('variants'), isFalse);
    await panel.tap(find.byKey(const ValueKey('variant:text')));
    await t.enterText(find.byType(TextFormField).last, 'Log');
    await panel.tap(find.text('Apply'));
    expect(panel.block!['variants'], {
      'narrow': {'text': 'Log'},
    });
    panel.redraw(() => panel.block!['text'] = 'Our journal');
    await t.pumpAndSettle();
    expect(
      find.textContaining('Inherits Our journal from Shared'),
      findsOneWidget,
    );
    await panel.tap(find.byTooltip('Reset target Content'));
    expect(panel.block, {
      'kind': 'heading',
      'id': 'hello',
      'text': 'Our journal',
    });
  });
  testWidgets('An override tracks its parent value until reset exposes it', (
    t,
  ) async {
    Data parent(int scale) => {
      'scope': 'Project',
      'rules': {
        'shared': {'scale': 110},
        'web': {'scale': scale, 'spacing': 24},
      },
    };
    final panel = Panel(
      t,
      ancestors: [
        parent(125),
        {
          'scope': 'Package',
          'rules': {
            'shared': {'spacing': 12},
          },
        },
      ],
      rules: const {
        'web': {'scale': 150, 'font': 'mono'},
        'native': {'font': 'serif'},
      },
    );
    await panel.show();
    await panel.choose('Style target', 'Web');
    expect(panel.writes, 0);
    expect(
      find.text('Set by Shipping · Web\nInherits 125% from Project · Web'),
      findsOneWidget,
    );
    expect(find.text('Inherits 12 px from Package · Shared'), findsOneWidget);
    panel.redraw(() => panel.ancestors = [parent(175)]);
    await t.pumpAndSettle();
    expect(find.text('150%'), findsOneWidget);
    expect(
      find.textContaining('Inherits 175% from Project · Web'),
      findsOneWidget,
    );
    await panel.tap(find.byTooltip('Reset text size'));
    expect(find.text('175%'), findsOneWidget);
    expect(panel.rules, {
      'web': {'font': 'mono'},
      'native': {'font': 'serif'},
    });
    await panel.tap(find.text('Reset target'));
    expect(panel.rules, {
      'native': {'font': 'serif'},
    });
    expect(panel.writes, 2);
    expect(find.text('Inherits System from Automatic'), findsOneWidget);
  });

  testWidgets(
    'Filter changes are inert and sparse edits keep canonical axis order',
    (t) async {
      final panel = Panel(t);
      await panel.show(width: 244, scale: 1.4);
      await panel.tap(find.text('Target filters'));
      await panel.choose('Platform', 'macOS');
      await panel.choose('Appearance', 'Dark');
      await panel.choose('Renderer', 'Native');
      await panel.choose('Width', 'Narrow');
      expect(panel.writes, 0);
      await panel.choose('density', 'Comfortable');
      await panel.choose('emphasis', 'Bold');
      await panel.choose('font', 'Serif');
      expect(panel.rules, {
        'native+narrow+dark+macos': {
          'density': 'comfortable',
          'emphasis': 'bold',
          'font': 'serif',
        },
      });
      await panel.choose('Style target', 'Shared');
      expect(panel.writes, 3);
      expect(find.text('Inherits By role from Automatic'), findsOneWidget);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'An overlapping target blocks ties per property and offers an intersection',
    (t) async {
      final panel = Panel(
        t,
        rules: const {
          'web': {'scale': 125},
          'native': {'scale': 110},
        },
      );
      await panel.show();
      await panel.tap(find.text('Target filters'));
      await panel.choose('Appearance', 'Dark');
      expect(
        t.widget<DropdownButton<Object>>(panel.field('scale')).onChanged,
        isNull,
      );
      expect(find.textContaining('Web already sets text size'), findsOneWidget);
      expect(panel.writes, 0);
      await panel.choose('spacing', '8 px');
      await panel.tap(find.text('Use Web + Dark'));
      expect(find.text('Inherits 125% from Shipping · Web'), findsOneWidget);
      expect(find.text('Inherits 8 px from Shipping · Dark'), findsOneWidget);
      await panel.choose('scale', '150%');
      expect(panel.rules, {
        'web': {'scale': 125},
        'native': {'scale': 110},
        'dark': {'spacing': 8},
        'web+dark': {'scale': 150},
      });
    },
  );

  testWidgets(
    'Custom colors require six hex digits and can be applied from the keyboard',
    (t) async {
      final panel = Panel(t);
      await panel.show();
      await panel.choose('accent', 'Custom accent');
      await t.enterText(find.byType(TextField), '#abcd');
      await panel.tap(find.text('Apply'));
      expect(panel.writes, 0);
      expect(find.byType(AlertDialog), findsOneWidget);
      await t.enterText(find.byType(TextField), '#af3cc5');
      await t.testTextInput.receiveAction(TextInputAction.done);
      await t.pumpAndSettle();
      expect(panel.rules, {
        'shared': {'accent': '#AF3CC5'},
      });
      await panel.choose('accent', 'Custom accent');
      await t.enterText(find.byType(TextField), '#ffffee');
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
      expect(panel.writes, 1);
    },
  );

  testWidgets('Custom values are bounded whole numbers', (t) async {
    final panel = Panel(t);
    await panel.show();
    for (final (property, label, invalid, valid) in [
      ('scale', 'text size', '79', 127),
      ('radius', 'corner radius', '49', 0),
      ('spacing', 'spacing', '0.1', 64),
    ]) {
      await panel.choose(property, 'Custom $label');
      await t.enterText(find.byType(TextField), invalid);
      await panel.tap(find.text('Apply'));
      expect(find.byType(AlertDialog), findsOneWidget);
      await t.enterText(find.byType(TextField), '$valid');
      await panel.tap(find.text('Apply'));
      expect(panel.rules['shared'][property], valid);
    }
    expect(panel.writes, 3);
  });
  testWidgets('Keyboard navigation edits and resets a named property', (
    t,
  ) async {
    final panel = Panel(t);
    await panel.show();
    final control = panel.field('font');
    expect(t.getSemantics(control).label, contains('Font'));
    Future<void> press(LogicalKeyboardKey key) async {
      await t.sendKeyEvent(key);
      await t.pumpAndSettle();
    }

    bool focused(Finder item) =>
        t.getSemantics(item).flagsCollection.isFocused == Tristate.isTrue;
    for (var i = 0; i < 8 && !focused(control); i++) {
      await press(LogicalKeyboardKey.tab);
    }
    expect(focused(control), isTrue);
    await press(LogicalKeyboardKey.enter);
    expect(find.text('Serif'), findsOneWidget);
    await press(LogicalKeyboardKey.arrowDown);
    await press(LogicalKeyboardKey.enter);
    expect(panel.rules, {
      'shared': {'font': 'serif'},
    });
    await press(LogicalKeyboardKey.tab);
    expect(focused(find.byTooltip('Reset font')), isTrue);
    await press(LogicalKeyboardKey.enter);
    expect(panel.rules, isEmpty);
  });
}
