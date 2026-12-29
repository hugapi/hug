import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_design.dart';

const file = 'activities.py';
const create = '$file:create_activity',
    result = '$file:activities',
    exportKey = '$file:export_activity';

Data visualSource() => {
  'version': 1,
  'scope': file,
  'editable': true,
  'revision': 'reviewed',
  'layout': 'grid',
  'preference': 'inherit',
  'order': <int>[],
  'organization': {'hidden': <String>[], 'groups': <String, String>{}},
  'targets': [create, result, exportKey],
  'tools': {
    for (final (i, k) in [result, create, exportKey].indexed)
      k: {
        'name': k.split(':').last,
        'target': i,
        'title': ['Activities', 'Create activity', 'Export activity'][i],
        'button': 'Submit',
        'fields': [
          if (k != result)
            {
              'name': 'title',
              'label': 'Title',
              'control': 'text',
              'required': true,
              'type': 'str',
              'hint': '',
              'choices': <String>[],
            },
        ],
      },
  },
  'results': {
    result: {
      'columns': ['title', 'author', 'timestamp'],
    },
  },
  'design': {'blocks': <Data>[], 'results': <String, dynamic>{}},
};

void main() {
  test('Copy a passive list and visible writer across nested groups with responsive views', () {
    final source = visualSource();
    source['organization']['hidden'] = [exportKey];
    source['results'][result]['passive_after'] = [create, exportKey];
    source['design']['blocks'] = [
      {
        'kind': 'row',
        'id': 'layout',
        'children': [
          {'kind': 'tool', 'id': 'entry', 'target': create},
          {
            'kind': 'column',
            'id': 'history',
            'children': [
              {'kind': 'heading', 'id': 'title', 'text': 'History'},
              {'kind': 'tool', 'id': 'recent', 'target': result},
            ],
          },
        ],
      },
    ];
    source['design']['results'][result] = {
      'wide': {'kind': 'table'},
      'narrow': {
        'kind': 'cards',
        'fields': ['title'],
        'title': 'title',
      },
    };
    final model = VisualDesign(source);
    expect(model.placedReader && model.placedForms, isTrue);
    final row = model.formPage()['children'].single;
    expect(row['kind'], 'row');
    final table = row['children'].last['children'].last;
    expect(table['columns'], ['title', 'author', 'timestamp']);
    expect(table['refresh_on'], row['children'].first['binding']);
    for (final mutation in <void Function(Data)>[
      (s) => s['organization']['hidden'] = [],
      (s) => s['design']['blocks'].first['gap'] = 10,
      (s) => s['design']['results'][result]['narrow']['search'] = true,
      (s) => s['design']['results'][result]['targets'] = [],
    ]) {
      final copy = jsonDecode(jsonEncode(source)) as Data;
      mutation(copy);
      expect(VisualDesign(copy).formPage, throwsFormatException);
    }
  });
  test(
    'Pin only the visible pair without changing order or creating a page',
    () {
      final source = visualSource();
      source['results'][result]['after'] = [create];
      final model = VisualDesign(source);
      expect(model.canPinPair, isFalse);
      model.exclude(exportKey);
      expect(model.canPinPair, isTrue);
      final before = jsonEncode(model.preview);
      model.pinPair();
      expect(model.canPinPair, isFalse);
      expect(model.formPage, throwsFormatException);
      expect(jsonEncode(model.preview), before);
      model.step(redo: false);
      expect(model.blocks, isEmpty);
      model.step(redo: true);
      model.saved = jsonEncode(model.draft);
      final children = model.formPage()['children'] as List;
      expect(children.map((c) => c['kind']), ['form', 'table']);
      expect(jsonEncode(children), isNot(contains(exportKey)));
    },
  );

  test(
    'Copy one explicit reader with its original success edge and public fields',
    () {
      final source = visualSource();
      source['results'][result]['after'] = [create];
      source['design']['blocks'] = [
        {'kind': 'heading', 'id': 'title', 'text': 'Work log'},
        {'kind': 'tool', 'id': 'history', 'target': result},
        {'kind': 'tool', 'id': 'entry', 'target': create},
      ];
      source['design']['forms'] = {
        create: {
          'clear_on_success': ['title'],
          'focus_on_success': 'title',
        },
      };
      final model = VisualDesign(source);
      expect(model.placedReader, isTrue);
      final nodes = model.formPage()['children'] as List;
      expect(nodes, hasLength(3));
      expect(nodes[1], {
        'kind': 'table',
        'target': {'path': file, 'name': 'activities'},
        'columns': ['title', 'author', 'timestamp'],
        'refresh_on': nodes.last['binding'],
        'page_size': 20,
        'refresh_every': null,
      });
      expect(nodes.last['clear_on_success'], ['title']);
      expect(nodes.last['focus_on_success'], 'title');
      expect(jsonEncode(nodes), isNot(contains('export_activity')));
      for (final mutation in <void Function(Data)>[
        (s) => s['results'][result].remove('after'),
        (s) => s['results'][result]['after'] = [create, exportKey],
        (s) => s['results'][result]['page_size'] = 25,
        (s) => s['results'][result]['filters'] = [
          {'name': 'station'},
        ],
        (s) => s['design']['results'][result] = {
          'shared': {'kind': 'summary'},
        },
        (s) => s['design']['forms'][create]['confirmation'] = 'Write?',
        (s) => s['organization']['hidden'] = [result],
        (s) => s['design']['blocks'].last['label'] = 'Special',
      ]) {
        final copy = jsonDecode(jsonEncode(source)) as Data;
        mutation(copy);
        expect(VisualDesign(copy).formPage, throwsFormatException);
      }
    },
  );
  test(
    'A second view never owns the reader, its settings or synthetic samples',
    () {
      final source = visualSource()..['snapshots'] = true;
      source['results'][result]['passive_after'] = [create];
      source['design']['results'][result] = {
        'narrow': {
          'kind': 'cards',
          'fields': ['title'],
        },
      };
      final model = VisualDesign(source);
      final id = model.addSnapshot(result, 'list')!;
      Data view() => model.preview.firstWhere((b) => b['id'] == id);
      expect(view()['form'], isNull);
      expect(view()['snapshot']['presentation']['narrow']['fields'], ['title']);
      model.update({...view(), 'view': 'grid'});
      expect(view()['view'], 'grid');
      expect(jsonEncode(model.blocks), isNot(contains('"snapshot":')));
      expect(model.design['results'], source['design']['results']);
      for (final key in [result, create]) {
        model.exclude(key);
        expect(model.rejection, contains('second view'));
        expect(model.members, contains(key));
      }
      model.edit(
        () => model.design['results'][result]['narrow']['kind'] = 'summary',
      );
      expect(model.rejection, contains('second view'));
      expect(view()['snapshot']['presentation']['narrow']['kind'], 'cards');
      model.remove(view());
      model.step(redo: false);
      expect(view()['view'], 'grid');
      model.step(redo: true);
      model.exclude(result);
      expect(model.members, isNot(contains(result)));
    },
  );

  test('A leading snapshot preserves automatic placement and needs an eligible source', () {
    final source = visualSource();
    source['results'][result]['after'] = [create];
    expect(VisualDesign(source).canShowSnapshot(result), isFalse);
    source['snapshots'] = true;
    source['design']['blocks'] = [
      {'id': 'extra', 'kind': 'snapshot', 'target': result, 'view': 'cards'},
    ];
    final model = VisualDesign(source);
    expect(
      model.preview.where((b) => b['kind'] == 'tool' && b['target'] == result),
      hasLength(1),
    );
    model.insert('text', after: 'extra');
    expect(model.blocks.map((b) => b['kind']), ['snapshot', 'text']);
    for (final kind in ['calendar', 'chart', 'selection', 'custom']) {
      source['design']['results'][result] = {
        'targets': {
          'web': {'kind': kind},
        },
      };
      expect(VisualDesign(source).canShowSnapshot(result), isFalse);
    }
  });

  test('Order follows copies and reparenting without mutating the source', () {
    final source = visualSource();
    source['design']['blocks'] = [
      {
        'kind': 'column',
        'id': 'shelf',
        'children': [
          {'id': 'a', 'kind': 'text', 'text': 'First'},
          {'id': 'b', 'kind': 'text', 'text': 'Last'},
        ],
        'variants': {
          'narrow': {
            'layout': 'row',
            'order': ['b', 'a'],
          },
        },
      },
    ];
    final model = VisualDesign(source);
    final copy = model.insert(
      'column',
      after: 'shelf',
      copy: model.blocks.first,
    );
    final group = model.blocks.singleWhere((n) => n['id'] == copy);
    expect(
      group['variants']['narrow']['order'],
      VisualDesign.children(group).reversed.map((n) => n['id']).toList(),
    );
    dynamic current() => model.blocks.first['variants']['narrow'];
    expect(current()['order'], ['b', 'a']);
    model.move('a', 0, parent: copy);
    expect(current()['order'], ['b']);
    model.move('b', 1, parent: copy);
    expect(current(), {'layout': 'row'});
    model.step(redo: false);
    model.step(redo: false);
    expect(current()['order'], ['b', 'a']);
  });
  for (final curated in [false, true]) {
    test('Restore an implicit tool into its group with curated=$curated', () {
      final source = jsonDecode(jsonEncode(visualSource())) as Data;
      source['organization']['groups'] = {
        create: 'Visitors',
        exportKey: 'Visitors',
        result: 'Stock',
      };
      if (curated) {
        source['design']['members'] = [create, result];
      } else {
        source['organization']['hidden'] = [exportKey];
      }
      source['sections'] = [
        {
          'label': 'Visitors',
          'names': ['create_activity'],
        },
        {
          'label': 'Stock',
          'names': ['activities'],
        },
      ];
      final model = VisualDesign(source);
      List<String> order() =>
          model.preview.map((b) => b['target'] as String).toList();
      expect(order(), [create, result]);
      model.exclude(exportKey);
      expect(order(), [create, exportKey, result]);
      expect(model.blocks, isEmpty);
      model.step(redo: false);
      expect(order(), [create, result]);
      model.step(redo: true);
      expect(order(), [create, exportKey, result]);
      expect(
        VisualDesign({
          ...source,
          'organization': model.draft['organization'],
          'design': model.design,
        }).members,
        order(),
      );
    });
  }
  test('Only hidden tools lose their place when ordering groups', () {
    final source = jsonDecode(jsonEncode(visualSource())) as Data;
    source['organization']['groups'] = {
      create: 'Visitors',
      exportKey: 'Visitors',
    };
    final model = VisualDesign(source);
    model.exclude(create);
    expect(model.members, [result, exportKey]);
    model.exclude(create);
    model.curate(true);
    model.exclude(create);
    expect(model.members, [exportKey, result]);
  });
  test('Restoring a grouped tool keeps its explicit placement before implicit tools', () {
    final source = visualSource();
    source['organization']['groups'] = {
      create: 'Visitors',
      exportKey: 'Visitors',
    };
    source['organization']['hidden'] = [exportKey];
    source['design']['blocks'] = <Data>[
      {'kind': 'tool', 'id': 'pinned', 'target': exportKey},
    ];
    final model = VisualDesign(source);
    model.exclude(exportKey);
    expect(model.preview.map((b) => b['target']), [exportKey, create, result]);
    expect(model.preview.first['id'], 'pinned');
    expect(model.blocks, source['design']['blocks']);
  });

  test('Unassigned tools get a distinct group until the last named group is hidden', () {
    final source = visualSource();
    source['organization']['groups'] = {
      create: 'Other tools',
      result: 'Other tools +',
    };
    final model = VisualDesign(source);
    String? label() => model.preview.singleWhere(
      (b) => b['target'] == exportKey,
    )['form']['group'];
    expect(label(), 'Other tools + +');
    expect(model.dirty, isFalse);
    model.exclude(result);
    expect(label(), 'Other tools +');
    model.exclude(create);
    expect(label(), isNull);
    model.step(redo: false);
    expect(label(), 'Other tools +');
  });
  test('Membership explains newly automatic calls and surviving writers by identity', () {
    final source = jsonDecode(jsonEncode(visualSource())) as Data;
    source['results'][result]['after'] = [create, exportKey, 'other.py:secret'];
    source['design']['members'] = [result];
    final model = VisualDesign(source);
    expect(model.membershipReview(), isEmpty);
    final message = model
        .membershipReview(returningToAutomatic: true)
        .join(' ');
    expect(message, contains('Opening the app can call $result'));
    expect(message, contains(create));
    expect(message, contains(exportKey));
    expect(message, isNot(contains('secret')));
    expect(model.members, [result]);
    expect(model.dirty, isFalse);
    model.curate(false);
    expect(
      model.membershipReview().join(' '),
      contains('Opening the app can call $result'),
    );
    final revised = VisualDesign({...source, 'design': model.design});
    revised.exclude(create);
    final review = revised.membershipReview().join(' ');
    expect(review, contains('Stop refreshing $result after $create'));
    expect(review, contains('successful submission to $exportKey'));
    expect(review, isNot(contains('Opening the app')));
    revised.exclude(exportKey);
    expect(
      revised.membershipReview().join(' '),
      contains('Automatic reads for $result stop'),
    );
  });

  test(
    'Mapping repairs retain the membership baseline for restored readers',
    () {
      final source = jsonDecode(jsonEncode(visualSource())) as Data;
      source['result_reset'] = {'target': result, 'width': 'wide'};
      source['organization']['hidden'] = [create];
      source['results'][result]['after'] = [create];
      final model = VisualDesign(source);
      expect(model.dirty, isTrue);
      expect(model.membershipReview(), isEmpty);
      model.exclude(create);
      final effect = model.membershipReview().join(' ');
      expect(effect, contains('Opening the app can call $result'));
      model.step(redo: false);
      expect(model.dirty, isTrue);
      expect(model.membershipReview(), isEmpty);
      model.step(redo: true);
      expect(model.membershipReview().join(' '), effect);
    },
  );

  test('Hidden tools stay excluded and passive list readers are not calls', () {
    final source = jsonDecode(jsonEncode(visualSource())) as Data;
    source['results'][result]['passive_after'] = [create];
    source['design']['members'] = [];
    source['organization']['hidden'] = [exportKey];
    final model = VisualDesign(source);
    model.curate(false);
    final review = model.membershipReview().join(' ');
    expect(review, contains('list snapshot'));
    expect(review, isNot(contains(exportKey)));
    expect(model.excluded, [exportKey]);
    model.step(redo: false);
    expect(model.membershipReview(), isEmpty);
  });

  test('Share a mapping without sharing reader facts, detach and undo', () {
    final source = jsonDecode(jsonEncode(visualSource())) as Data;
    source['results'][exportKey] = <String, dynamic>{
      ...source['results'][result],
      'after': [create],
    };
    source['design']['results'][result] = {
      'shared': {'kind': 'cards', 'title': 'title'},
    };
    final model = VisualDesign(source);
    expect(model.compatibleViews(exportKey), [result]);
    model.followView(exportKey, result);
    expect(model.resultSources, {exportKey: result});
    expect(model.following(result), [exportKey]);
    Data preview(String reader) =>
        model.preview.firstWhere((b) => b['target'] == reader);
    expect(preview(exportKey)['result']['after'], [create]);
    expect(preview(result)['result']['after'], isNull);
    void map(String kind) {
      final block = preview(result);
      block['result']['presentation'] = {
        'shared': {'kind': kind},
      };
      model.update(block);
    }

    map('grid');
    expect(
      preview(exportKey)['result']['presentation']['shared']['kind'],
      'grid',
    );
    model.exclude(result);
    expect(model.rejection, contains('Detach'));
    model.detachView(exportKey);
    expect(model.resultSources, isEmpty);
    map('list');
    expect(
      preview(exportKey)['result']['presentation']['shared']['kind'],
      'grid',
    );
    model.step(redo: false);
    model.step(redo: false);
    expect(model.resultSources, {exportKey: result});
    expect(model.design['results'].containsKey(exportKey), false);
    model.step(redo: true);
    expect(model.resultSources, isEmpty);
    source['results'][exportKey]['columns'] = ['title'];
    expect(model.compatibleViews(exportKey), isEmpty);
  });

  test('Paged reader cannot outlive its last writer in a draft', () {
    final source = jsonDecode(jsonEncode(visualSource())) as Data;
    source['results'][result]['page_size'] = 2;
    source['results'][result]['after'] = [create];
    final model = VisualDesign(source);
    model.exclude(create);
    expect(model.rejection, contains('linked writer'));
    expect(model.dirty, false);
    model.exclude(result);
    model.exclude(create);
    expect(model.members, [exportKey]);
    model.exclude(result);
    expect(model.rejection, contains('linked writer'));
    expect(model.members, [exportKey]);
  });

  test(
    'Independent form visibility stays out of behavior and review metadata',
    () {
      final source = jsonDecode(jsonEncode(visualSource())) as Data;
      source['tools'][exportKey]['manual_visibility'] = true;
      source['form_options'] = true;
      final model = VisualDesign(source);
      Data tool() => model.preview.firstWhere((b) => b['target'] == exportKey);
      expect(tool()['manual_visibility'], true);
      model.update({
        ...tool(),
        'variants': {
          'narrow': {'visible': false},
        },
      });
      expect(jsonEncode(model.draft), isNot(contains('manual_visibility')));
      expect(model.blocks.last['variants']['narrow']['visible'], false);
      final saved = jsonEncode(model.draft);
      model.update({
        ...tool(),
        'options': {'confirmation': 'Proceed?'},
      });
      expect(model.rejection, contains('Reset target visibility'));
      expect(jsonEncode(model.draft), saved);
      model.edit(() => model.draft['layout'] = 'sidebar');
      expect(model.rejection, contains('Reset target visibility'));
      expect(jsonEncode(model.draft), saved);
      model.step(redo: false);
      expect(model.dirty, false);
      model.edit(() => model.draft['layout'] = 'sidebar');
      expect(tool().containsKey('manual_visibility'), false);
    },
  );
  test(
    'Draft copying keeps a visible writer, projected text and a separate form',
    () {
      final source = jsonDecode(jsonEncode(visualSource())) as Data;
      source['results'][result]['passive_after'] = [create];
      source['results'][result]['copy_columns'] = ['title', 'author'];
      source['design']['results'][result] = {
        'shared': {'kind': 'selection', 'title': 'title'},
      };
      final model = VisualDesign(source);
      model.prefill(result, {
        'target': exportKey,
        'fields': {'title': 'title'},
      });
      for (final id in [create, result, exportKey]) {
        model.exclude(id);
        expect(model.rejection, contains('Disconnect'));
        expect(model.members, contains(id));
      }
      final reader = model.preview.firstWhere((b) => b['target'] == result);
      reader['result']['presentation'] = {
        'shared': {
          'kind': 'selection',
          'title': 'author',
          'fields': ['author'],
        },
      };
      model.update(reader);
      expect(model.rejection, contains('Disconnect'));
      model.prefill(result, null);
      expect(model.dirty, isFalse);
      model.step(redo: false);
      expect(model.prefills[result]['target'], exportKey);
      model.step(redo: true);
      expect(model.prefills, isEmpty);
      model.exclude(create);
      expect(model.members, isNot(contains(create)));
    },
  );

  test('Optional choices remain unset on an inferred screen', () {
    final source = visualSource();
    final f = source['tools'][create]['fields'][0] as Data;
    f.addAll(<String, Object>{
      'control': 'nullable_select',
      'required': false,
      'nullable': true,
      'choices': ['earlier', 'later'],
    });
    final model = VisualDesign(source);
    final preview = model.preview.firstWhere((b) => b['target'] == create);
    expect(preview['form']['fields'][0]['default'], isNull);
  });

  test('Compare only presentation values and preserve both revisions', () {
    final model = VisualDesign(visualSource());
    final disk = VisualDesign(visualSource()..['revision'] = 'nonpublic-token');
    expect(model.compareLayout(disk), contains('No differences'));
    model.exclude(exportKey);
    disk.draft['layout'] = 'stack';
    final before = jsonEncode(model.proposal());
    final diff = model.compareLayout(disk);
    expect(diff, contains('Disk   "stack"'));
    expect(diff, contains(exportKey));
    expect(diff, isNot(contains('nonpublic-token')));
    expect(jsonEncode(model.proposal()), before);
    expect(disk.hidden, isEmpty);
  });

  test('Content above an automatic module keeps the tail inferred', () {
    final design = VisualDesign(visualSource());
    expect(design.preview.map((b) => b['target']), [create, result, exportKey]);
    final first = design.insert('heading');
    design.update({'id': first, 'kind': 'heading', 'text': 'F'});
    design.update({'id': first, 'kind': 'heading', 'text': 'Field notes'});
    design.insert('text', after: first);
    expect(design.blocks.map((b) => b['kind']), ['heading', 'text']);
    design.exclude(exportKey);
    final writer = design.visible[2]['id'];
    design.move(writer, 4);
    expect(design.preview.map((b) => b['target']), [
      null,
      null,
      result,
      create,
    ]);
    final change = design.proposal();
    expect(change['visual_revision'], 'reviewed');
    expect(change['organization']['hidden'], [exportKey]);
    expect(jsonEncode(change), isNot(contains('Example')));
    expect(jsonEncode(change), isNot(contains('fields')));
    for (var i = 0; i < 5; i++) {
      design.step(redo: false);
    }
    expect(design.dirty, isFalse);
    for (var i = 0; i < 5; i++) {
      design.step(redo: true);
    }
    expect(design.proposal(), change);
  });

  test('Move and exclude keep the view with its qualified source', () {
    final design = VisualDesign(visualSource());
    final reader = design.preview[1];
    final views = {
      'narrow': {'kind': 'cards', 'title': 'title'},
      'wide': {'kind': 'table'},
    };
    design.update({
      ...reader,
      'result': {'presentation': views},
    });
    design.move(reader['id'], 0);
    design.exclude(result);
    expect(design.preview.where((b) => b.containsKey('result')), isEmpty);
    design.exclude(result);
    expect(design.preview.first['result']['presentation'], views);
    design.update({
      ...reader,
      'result': {'presentation': <String, dynamic>{}},
    });
    expect(design.design['results'], isEmpty);
    design.step(redo: false);
    expect(design.design['results'][result], views);
    design.insert('spacer');
    expect(design.future, isEmpty);
  });

  test('Private or unsupported document revisions are never editable', () {
    expect(
      () => VisualDesign({...visualSource(), 'editable': false}),
      throwsFormatException,
    );
    expect(
      () => VisualDesign({...visualSource(), 'version': 2}),
      throwsFormatException,
    );
  });
  test(
    'A curated empty selection stays empty; hidden children survive regrouping',
    () {
      final model = VisualDesign(visualSource());
      final group = model.insert('card');
      final writer = model.visible[1]['id'];
      model.move(writer, 0, parent: group);
      expect(
        VisualDesign.children(model.preview.first).single['target'],
        create,
      );
      expect(model.duplicable(model.visible.first), isFalse);
      model.curate(true);
      for (final key in [create, result, exportKey]) {
        model.exclude(key);
      }
      expect(model.design['members'], isEmpty);
      expect(VisualDesign.children(model.preview.single), isEmpty);
      model.update({...model.preview.single, 'padding': 20});
      model.exclude(create);
      expect(
        VisualDesign.children(model.preview.single).single['target'],
        create,
      );
      model.remove(model.preview.single);
      expect(model.visible.single['id'], writer);
      model.step(redo: false);
      expect(model.visible.single['padding'], 20);
      model.curate(false);
      expect(model.members.length, 3);
      expect(jsonEncode(model.proposal()), isNot(contains('Example')));
    },
  );

  test(
    'Nesting rejects cycles and copies a display subtree with fresh ids',
    () {
      final model = VisualDesign(visualSource());
      final row = model.insert('row');
      final column = model.insert('column', parent: row);
      model.insert('heading', parent: column);
      final before = jsonEncode(model.proposal());
      model.move(row, 0, parent: column);
      expect(jsonEncode(model.proposal()), before);
      model.insert('row', after: row, copy: model.preview.first);
      expect(
        VisualDesign.flatten(model.blocks).map((b) => b['id']).toSet().length,
        6,
      );
    },
  );

  test('Collection renames retarget nested tools and references only', () {
    final source = visualSource();
    source['design'] = {
      'members': [create, result],
      'blocks': [
        {'id': 'notes', 'kind': 'text', 'text': result},
        {
          'id': 'panel',
          'kind': 'card',
          'children': [
            {'kind': 'tool', 'id': 'entry', 'target': create},
            {'kind': 'tool', 'id': 'list', 'target': result},
          ],
        },
      ],
      'results': {
        result: {
          'wide': {
            'kind': 'table',
            'fields': ['title'],
          },
        },
      },
    };
    source['organization'] = {
      'hidden': [result],
      'groups': {create: result},
    };
    final model = VisualDesign(source);
    final previous = jsonEncode(model.draft);
    final proposal = model.collectionDraft(
      {'path': file, 'writer': 'create_activity', 'reader': 'activities'},
      {'path': 'notes.py', 'writer': 'add', 'reader': 'recent'},
    );
    final visual = proposal['visual'];
    final children = visual['blocks'][1]['children'];
    expect(children[0]['target'], 'notes.py:add');
    expect(children[1]['target'], 'notes.py:recent');
    expect(visual['members'], ['notes.py:add', 'notes.py:recent']);
    expect(visual['results']['notes.py:recent']['wide']['fields'], ['title']);
    expect(visual['results'].containsKey(result), isFalse);
    expect(visual['blocks'][0]['text'], result);
    expect(proposal['organization']['hidden'], ['notes.py:recent']);
    expect(proposal['organization']['groups'], {'notes.py:add': result});
    expect(jsonEncode(model.draft), previous);
    expect(model.dirty, isFalse);
  });

  test('Decorative layers reject tools even when nested and excluded', () {
    final model = VisualDesign(visualSource());
    final writer = model.visible.first['id'];
    final stack = model.insert('stack');
    final inset = model.insert('column', parent: stack);
    final card = model.insert('card');
    expect(model.canMove(writer, stack), isFalse);
    expect(model.canMove(writer, inset), isFalse);
    expect(model.canMove(card, inset), isTrue);
    model.move(writer, 0, parent: card);
    model.exclude(create);
    final before = jsonEncode(model.proposal());
    expect(model.canMove(card, inset), isFalse);
    model.move(card, 0, parent: inset);
    model.move(writer, 0, parent: stack);
    expect(jsonEncode(model.proposal()), before);
    model.exclude(create);
    expect(VisualDesign.children(model.visible.first).single['target'], create);
  });
}
