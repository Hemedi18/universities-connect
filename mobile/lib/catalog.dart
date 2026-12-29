part of 'main.dart';

class Feed extends StatefulWidget {
  const Feed({super.key, this.mode = 'item', this.seller});
  final String mode;
  final int? seller;
  @override
  State<Feed> createState() => _FeedState();
}

class _FeedState extends State<Feed> {
  final search = TextEditingController(), scroll = ScrollController();
  final items = <Data>[];
  Timer? debounce;
  int version = 0, revision = -1;
  int? next = 1, category;
  String sort = '', area = '', savedKey = '';
  bool loading = false, compact = false;
  String? error;
  Data? shop;
  bool get stores => widget.mode == 'shops';
  bool get saved => widget.mode == 'saved';
  bool get mine => widget.mode == 'business/manage';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final market = context.market;
    if (saved && market.saving.isNotEmpty) return;
    final key = saved ? market.saved.join(',') : '';
    if (revision != market.revision || savedKey != key) {
      revision = market.revision;
      savedKey = key;
      load(reset: true);
    }
  }

  @override
  void dispose() {
    debounce?.cancel();
    search.dispose();
    scroll.dispose();
    super.dispose();
  }

  Future<void> load({bool reset = false}) async {
    if (!reset && (loading || next == null)) return;
    if (reset) {
      next = 1;
      items.clear();
      if (scroll.hasClients) scroll.jumpTo(0);
    }
    final stamp = ++version;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final path = widget.seller != null
          ? 'shops/${widget.seller}/'
          : '${widget.mode}/';
      final url = Uri(
        path: path,
        queryParameters: {
          'page': '$next',
          if (search.text.trim().isNotEmpty) 'q': search.text.trim(),
          if (category != null) 'category': '$category',
          if (sort.isNotEmpty) 'sort': sort,
          if (area.isNotEmpty) 'area': area,
        },
      );
      final data = await context.store.request(url.toString());
      if (!mounted || stamp != version) return;
      items.addAll(rows(data['results']));
      next = data['next'];
      shop = data['shop'];
    } catch (e) {
      if (mounted && stamp == version) error = e.toString();
    } finally {
      if (mounted && stamp == version) {
        setState(() {
          loading = false;
        });
      }
    }
  }

  Future<void> filter() async {
    String location = area;
    String chosen = sort;
    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, update) => SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(
            18,
            0,
            18,
            22 + MediaQuery.viewInsetsOf(ctx).bottom,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('Eneo', style: strong.copyWith(fontSize: 18)),
              gap,
              TextFormField(
                initialValue: area,
                onChanged: (s) => location = s,
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.location_on_outlined),
                  hintText: 'Mbweni, Kariakoo, UDSM…',
                ),
              ),
              gap,
              if (!stores) ...[
                const Text('Panga bidhaa', style: strong),
                Wrap(
                  spacing: 6,
                  children: [
                    for (final opt in {
                      '': 'Mpya',
                      'low': 'Bei nafuu',
                      'high': 'Bei kubwa',
                      'popular': 'Maarufu',
                    }.entries)
                      ChoiceChip(
                        label: Text(opt.value),
                        selected: chosen == opt.key,
                        onSelected: (_) => update(() => chosen = opt.key),
                      ),
                  ],
                ),
                gap,
              ],
              Row(
                children: [
                  TextButton(
                    onPressed: () {
                      location = "";
                      chosen = '';
                      Navigator.pop(ctx, true);
                    },
                    child: const Text('Futa'),
                  ),
                  const Spacer(),
                  FilledButton(
                    onPressed: () => Navigator.pop(ctx, true),
                    child: const Text('Onyesha'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
    if (ok == true && mounted) {
      area = location.trim();
      sort = chosen;
      await load(reset: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final categories = context.market.categories.where(
      (e) => e['parent_id'] == null,
    );
    final list = compact || mine;
    final scale = MediaQuery.textScalerOf(context).scale(14) / 14;
    return Column(
      children: [
        if (!saved && !mine)
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(11, 0, 8, 4),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: search,
                    textInputAction: TextInputAction.search,
                    style: const TextStyle(fontSize: 14),
                    onChanged: (s) {
                      setState(() {});
                      debounce?.cancel();
                      debounce = Timer(
                        const Duration(milliseconds: 350),
                        () => load(reset: true),
                      );
                    },
                    onSubmitted: (_) {
                      debounce?.cancel();
                      load(reset: true);
                    },
                    decoration: InputDecoration(
                      hintText: stores
                          ? 'Tafuta duka au eneo'
                          : widget.seller != null
                          ? 'Tafuta dukani hapa'
                          : 'Bidhaa, eneo au duka',
                      prefixIcon: const Icon(Icons.search_rounded, size: 21),
                      contentPadding: const EdgeInsets.symmetric(vertical: 10),
                      isDense: true,
                      fillColor: paper,
                      suffixIcon: search.text.isEmpty
                          ? null
                          : IconButton(
                              icon: const Icon(Icons.close, size: 17),
                              onPressed: () {
                                search.clear();
                                load(reset: true);
                              },
                            ),
                    ),
                  ),
                ),
                if (widget.seller == null)
                  IconButton(
                    tooltip: 'Eneo na mpangilio',
                    onPressed: filter,
                    icon: Badge(
                      isLabelVisible: area.isNotEmpty || sort.isNotEmpty,
                      child: const Icon(Icons.tune_rounded, size: 21),
                    ),
                  ),
                if (!stores)
                  IconButton(
                    tooltip: 'Badili mpangilio',
                    onPressed: () => setState(() => compact = !compact),
                    icon: Icon(
                      compact
                          ? Icons.grid_view_rounded
                          : Icons.view_agenda_outlined,
                      size: 20,
                    ),
                  ),
              ],
            ),
          ),
        if (!saved && !mine && widget.seller == null)
          Container(
            height: 41,
            color: Colors.white,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.fromLTRB(11, 1, 8, 9),
              children: [
                if (area.isNotEmpty)
                  Chip(
                    label: Text(area),
                    onDeleted: () {
                      area = '';
                      load(reset: true);
                    },
                  ),
                for (final cat in <Data>[
                  {'name': 'Zote', 'id': null},
                  ...categories,
                ])
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: Material(
                      color: category == cat['id'] ? jade : paper,
                      borderRadius: BorderRadius.circular(12),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(12),
                        onTap: () {
                          category = cat['id'];
                          load(reset: true);
                        },
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 14),
                          child: Center(
                            child: Text(
                              cat['name'],
                              style: TextStyle(
                                color: category == cat['id']
                                    ? Colors.white
                                    : ink,
                                fontWeight: FontWeight.w600,
                                fontSize: 12.5,
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: () => load(reset: true),
            child: NotificationListener<ScrollNotification>(
              onNotification: (n) {
                if (n.metrics.axis == Axis.vertical &&
                    n.metrics.extentAfter < 370 &&
                    error == null &&
                    !loading &&
                    next != null) {
                  scheduleMicrotask(() {
                    if (mounted) load();
                  });
                }
                return false;
              },
              child: CustomScrollView(
                controller: scroll,
                physics: const AlwaysScrollableScrollPhysics(),
                keyboardDismissBehavior:
                    ScrollViewKeyboardDismissBehavior.onDrag,
                slivers: [
                  if (shop != null)
                    SliverToBoxAdapter(child: ShopHeader(shop!)),
                  if (items.isEmpty)
                    SliverFillRemaining(
                      hasScrollBody: false,
                      child: loading
                          ? const Center(child: CircularProgressIndicator())
                          : Empty(
                              error ??
                                  (saved
                                      ? 'Gusa moyo kwenye bidhaa ili uihifadhi.'
                                      : mine
                                      ? 'Bado huna bidhaa. Ongeza bidhaa yako ya kwanza.'
                                      : stores
                                      ? 'Hakuna duka lililopatikana.'
                                      : 'Hakuna bidhaa zilizopatikana.'),
                              retry: error == null
                                  ? null
                                  : () => load(reset: true),
                            ),
                    ),
                  SliverPadding(
                    padding: const EdgeInsets.all(9),
                    sliver: SliverLayoutBuilder(
                      builder: (_, constraints) {
                        final w = constraints.crossAxisExtent;
                        final count = stores
                            ? math.max(1, (w / 330).floor())
                            : list
                            ? 1
                            : math.max(
                                scale > 1.35 ? 1 : 2,
                                (w / (168 * math.max(scale, 1))).floor(),
                              );
                        final tile = (w - 9 * (count - 1)) / count;
                        final height = stores
                            ? 166.0 + math.max(0, scale - 1) * 60
                            : list
                            ? 116.0 + math.max(0, scale - 1) * 90
                            : tile * .64 + 88 * math.max(1, scale);
                        return SliverGrid.builder(
                          gridDelegate:
                              SliverGridDelegateWithFixedCrossAxisCount(
                                crossAxisCount: count,
                                crossAxisSpacing: 9,
                                mainAxisSpacing: 9,
                                mainAxisExtent: height,
                              ),
                          itemCount: items.length,
                          itemBuilder: (_, i) => stores
                              ? ShopTile(items[i])
                              : ProductTile(items[i], list: list, mine: mine),
                        );
                      },
                    ),
                  ),
                  if (items.isNotEmpty && (next != null || error != null))
                    SliverToBoxAdapter(
                      child: Center(
                        child: loading
                            ? const Padding(
                                padding: EdgeInsets.all(10),
                                child: CircularProgressIndicator(),
                              )
                            : TextButton(
                                onPressed: () => load(),
                                child: Text(
                                  error == null
                                      ? 'Onyesha zaidi'
                                      : 'Jaribu tena',
                                ),
                              ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class Heart extends StatelessWidget {
  const Heart(this.id, {super.key});
  final int id;
  @override
  Widget build(BuildContext context) {
    final selected = context.market.saved.contains(id);
    return IconButton(
      tooltip: selected ? 'Ondoa kwenye hifadhi' : 'Hifadhi',
      onPressed: () async {
        try {
          await context.store.toggle(id);
        } catch (e) {
          if (context.mounted) context.info(e);
        }
      },
      icon: CircleAvatar(
        radius: 16,
        backgroundColor: Colors.white.withValues(alpha: .95),
        child: Icon(
          selected ? Icons.favorite_rounded : Icons.favorite_border_rounded,
          color: selected ? const Color(0xffcf3650) : ink,
          size: 19,
        ),
      ),
    );
  }
}

Widget caption(IconData icon, String text, {bool verified = false}) => Row(
  children: [
    Icon(icon, size: 13, color: muted),
    const SizedBox(width: 4),
    Flexible(
      child: Text(
        text,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: note,
      ),
    ),
    if (verified) const Icon(Icons.verified, size: 14, color: jade),
  ],
);
String stateLabel(Data p) => !p['available']
    ? (p['status'] == 'reserved'
          ? 'Imeagizwa'
          : p['status'] == 'sold'
          ? 'Imeuzwa'
          : 'Haipatikani')
    : p['condition'] == 'new'
    ? 'Mpya'
    : 'Imetumika';

class ProductTile extends StatelessWidget {
  const ProductTile(this.p, {super.key, this.list = false, this.mine = false});
  final Data p;
  final bool list, mine;
  @override
  Widget build(BuildContext context) {
    final picture = Stack(
      fit: StackFit.expand,
      children: [
        Photo(p['image']),
        if (!mine) Positioned(top: -2, right: -2, child: Heart(p['id'])),
        Positioned(
          left: 6,
          bottom: 6,
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
            decoration: BoxDecoration(
              color: const Color(0xc91b302c),
              borderRadius: BorderRadius.circular(7),
            ),
            child: Text(
              stateLabel(p),
              style: const TextStyle(
                fontSize: 10,
                color: Colors.white,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ),
      ],
    );
    final info = Padding(
      padding: const EdgeInsets.fromLTRB(9, 4, 8, 4),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.spaceEvenly,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            p['title'],
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: strong.copyWith(fontSize: 14, height: 1.18),
          ),
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              money(p['price']),
              style: strong.copyWith(
                fontSize: 16,
                height: 1.16,
                color: jade,
                fontWeight: FontWeight.w800,
              ),
            ),
          ),
          caption(
            Icons.place_outlined,
            p['area'] == '' ? 'Eneo halijawekwa' : p['area'],
          ),
          if (mine)
            Text("Zimebaki ${p['stock']}", style: note)
          else
            caption(
              Icons.storefront_outlined,
              p['shop'],
              verified: p['verified'],
            ),
          if (list && !mine)
            Text(
              "Zipo ${p['stock']}  ·  Angalau ${p['minimum']}",
              style: note,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
        ],
      ),
    );
    return Material(
      color: Colors.white,
      clipBehavior: Clip.antiAlias,
      borderRadius: BorderRadius.circular(15),
      child: InkWell(
        onTap: () => context.push(ProductPage(p['id'])),
        child: list
            ? Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  SizedBox(width: 108, child: picture),
                  Expanded(child: info),
                  if (mine)
                    IconButton(
                      tooltip: 'Hariri',
                      onPressed: () => context.push(Editor(id: p['id'])),
                      icon: const Icon(Icons.edit_outlined, size: 20),
                    ),
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AspectRatio(aspectRatio: 1 / .64, child: picture),
                  Expanded(child: info),
                ],
              ),
      ),
    );
  }
}

class ShopTile extends StatelessWidget {
  const ShopTile(this.shop, {super.key});
  final Data shop;
  @override
  Widget build(BuildContext context) => Material(
    color: Colors.white,
    clipBehavior: Clip.antiAlias,
    borderRadius: BorderRadius.circular(16),
    child: InkWell(
      onTap: () => context.push(ShopPage(shop['id'], shop['name'])),
      child: Column(
        children: [
          Expanded(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (shop['photos'].isEmpty)
                  Expanded(child: Photo(shop['logo'])),
                for (final url in shop['photos'])
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.all(1),
                      child: Photo(url),
                    ),
                  ),
              ],
            ),
          ),
          ListTile(
            dense: true,
            leading: const CircleAvatar(
              backgroundColor: tint,
              child: Icon(Icons.storefront_rounded, color: jade),
            ),
            title: Text(
              shop['name'],
              style: strong,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            subtitle: Text(
              "${shop['area']}  ·  Bidhaa ${shop['count']}",
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            trailing: const Icon(Icons.chevron_right),
          ),
        ],
      ),
    ),
  );
}

class ShopPage extends StatelessWidget {
  const ShopPage(this.id, this.name, {super.key});
  final int id;
  final String name;
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(name)),
    body: Feed(seller: id),
  );
}

class ShopHeader extends StatelessWidget {
  const ShopHeader(this.shop, {super.key});
  final Data shop;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(10, 8, 10, 0),
    child: block(
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          caption(
            Icons.place_outlined,
            shop['area'],
            verified: shop['verified'],
          ),
          if (shop['description'] != '') Text(shop['description']),
          if (context.market.user?['id'] != shop['id']) ...[
            gap,
            Contacts(shop['id'], shop['name'], shop['phone']),
          ],
        ],
      ),
    ),
  );
}
