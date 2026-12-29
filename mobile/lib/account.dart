part of 'main.dart';

Widget field(
  TextEditingController controller,
  String label, {
  String? hint,
  TextInputType? type,
  int lines = 1,
  bool secret = false,
  Widget? suffix,
}) => TextField(
  controller: controller,
  obscureText: secret,
  keyboardType: type,
  maxLines: lines,
  autocorrect: !secret,
  enableSuggestions: !secret,
  inputFormatters: type == TextInputType.number
      ? [FilteringTextInputFormatter.digitsOnly]
      : null,
  decoration: InputDecoration(
    labelText: label,
    hintText: hint,
    suffixIcon: suffix,
  ),
);

class Account extends StatelessWidget {
  const Account({super.key});
  @override
  Widget build(BuildContext context) {
    final me = context.market.user;
    return Scaffold(
      appBar: AppBar(title: const Text('Akaunti')),
      body: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          if (me == null) ...[
            const Text(
              'Ingia kuwasiliana na wauzaji, kuagiza au kuuza bidhaa.',
            ),
            gap,
            FilledButton(
              onPressed: () => context.push(const SignIn()),
              child: const Text('Ingia au jisajili'),
            ),
          ] else ...[
            block(
              Row(
                children: [
                  const CircleAvatar(
                    backgroundColor: tint,
                    child: Icon(Icons.person_outline, color: jade),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(person(me), style: strong.copyWith(fontSize: 18)),
                        Text(me['phone'] ?? '', style: note),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            gap,
            block(
              Column(
                children: [
                  ListTile(
                    leading: const Icon(Icons.storefront_outlined),
                    title: Text(me['shop']),
                    subtitle: const Text('Tazama duka langu'),
                    onTap: () => context.push(ShopPage(me['id'], me['shop'])),
                  ),
                  ListTile(
                    leading: const Icon(Icons.inventory_2_outlined),
                    title: const Text('Bidhaa zangu'),
                    onTap: () => context.push(const SellerPage()),
                  ),
                  ListTile(
                    leading: const Icon(Icons.receipt_long_outlined),
                    title: const Text('Oda nilizoweka'),
                    onTap: () => context.push(const Orders()),
                  ),
                  ListTile(
                    leading: const Icon(Icons.local_shipping_outlined),
                    title: const Text('Oda za wateja'),
                    onTap: () => context.push(const Orders(seller: true)),
                  ),
                ],
              ),
              padding: 0,
            ),
            gap,
            TextButton.icon(
              onPressed: () async {
                try {
                  await context.store.auth('logout', {});
                  if (context.mounted) Navigator.pop(context);
                } catch (e) {
                  if (context.mounted) context.info(e);
                }
              },
              icon: const Icon(Icons.logout),
              label: const Text('Toka kwenye akaunti'),
            ),
          ],
          gap,
          const Text(
            'Kubaliana na muuzaji kuhusu mahali pa kukutana na gharama ya usafiri. Kagua bidhaa na ulipe taslimu unapopokea.',
            style: note,
          ),
        ],
      ),
    );
  }
}

class SignIn extends StatefulWidget {
  const SignIn({super.key});
  @override
  State<SignIn> createState() => _SignInState();
}

class _SignInState extends State<SignIn> {
  final user = TextEditingController(),
      phone = TextEditingController(),
      email = TextEditingController(),
      password = TextEditingController(),
      code = TextEditingController();
  bool register = false, verify = false, busy = false, hide = true;
  @override
  void dispose() {
    for (final c in [user, phone, email, password, code]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> submit({bool resend = false}) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final action = resend
          ? 'resend-otp'
          : verify
          ? 'verify-otp'
          : register
          ? 'register'
          : 'login';
      final ok = await context.store.auth(
        action,
        verify
            ? {if (!resend) 'code': code.text.trim()}
            : {
                'username': user.text.trim(),
                'password': password.text,
                if (register) ...{
                  'phone': phone.text.trim(),
                  'email': email.text.trim(),
                },
              },
      );
      if (!mounted) return;
      if (ok) {
        Navigator.pop(context, true);
        return;
      }
      if (resend) context.info('Namba mpya imetumwa.');
      setState(() => verify = true);
    } catch (e) {
      if (mounted) context.info(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Brand()),
    body: ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text(
          verify
              ? 'Thibitisha barua pepe'
              : register
              ? 'Fungua akaunti'
              : 'Karibu tena',
          style: strong.copyWith(fontSize: 24),
        ),
        gap,
        if (verify) ...[
          const Text(
            'Weka namba ya uthibitisho iliyotumwa kwenye barua pepe yako.',
          ),
          gap,
          field(code, 'Namba ya uthibitisho', type: TextInputType.number),
        ] else ...[
          field(
            user,
            register ? 'Jina la mtumiaji' : 'Jina la mtumiaji au barua pepe',
          ),
          gap,
          if (register) ...[
            field(email, 'Barua pepe', type: TextInputType.emailAddress),
            gap,
            field(
              phone,
              'Namba ya simu',
              hint: '07XX XXX XXX',
              type: TextInputType.phone,
            ),
            gap,
          ],
          field(
            password,
            'Nenosiri',
            secret: hide,
            suffix: IconButton(
              icon: Icon(
                hide
                    ? Icons.visibility_outlined
                    : Icons.visibility_off_outlined,
              ),
              onPressed: () => setState(() => hide = !hide),
            ),
          ),
        ],
        gap,
        FilledButton(
          onPressed: busy ? null : () => submit(),
          child: Text(
            busy
                ? 'Subiri…'
                : verify
                ? 'Thibitisha'
                : register
                ? 'Jisajili'
                : 'Ingia',
          ),
        ),
        if (verify)
          TextButton(
            onPressed: busy ? null : () => submit(resend: true),
            child: const Text('Tuma namba tena'),
          )
        else
          TextButton(
            onPressed: busy ? null : () => setState(() => register = !register),
            child: Text(
              register ? 'Una akaunti? Ingia' : 'Huna akaunti? Jisajili',
            ),
          ),
      ],
    ),
  );
}

class SellerPage extends StatelessWidget {
  const SellerPage({super.key});
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Bidhaa zangu'),
      actions: [
        TextButton.icon(
          onPressed: () => context.push(const Orders(seller: true)),
          icon: const Icon(Icons.receipt_long_outlined),
          label: const Text('Oda'),
        ),
      ],
    ),
    body: const Feed(mode: 'business/manage'),
    bottomNavigationBar: bottom(
      SizedBox(
        width: double.infinity,
        child: FilledButton.icon(
          onPressed: () => context.push(const Editor()),
          icon: const Icon(Icons.add),
          label: const Text('Ongeza bidhaa'),
        ),
      ),
    ),
  );
}

class Editor extends StatefulWidget {
  const Editor({this.id, super.key});
  final int? id;
  @override
  State<Editor> createState() => _EditorState();
}

class _EditorState extends State<Editor> {
  final contact = TextEditingController();
  final title = TextEditingController(),
      price = TextEditingController(),
      stock = TextEditingController(text: '1'),
      area = TextEditingController(),
      meeting = TextEditingController(),
      description = TextEditingController();
  final images = <Uint8List>[];
  List<String> existing = [];
  String condition = 'new';
  int? category, previous;
  bool busy = false;
  String? error;
  @override
  void initState() {
    super.initState();
    contact.text = context.store.user?['phone'] ?? '';
    if (widget.id != null) load();
  }

  @override
  void dispose() {
    for (final c in [
      title,
      price,
      stock,
      area,
      meeting,
      description,
      contact,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> load() async {
    try {
      final p = await context.store.request('item/${widget.id}/');
      if (!mounted) return;
      setState(() {
        error = null;
        title.text = p['title'];
        price.text = p['price'].toString();
        previous = p['stock'];
        stock.text = previous! > 0 ? previous.toString() : '';
        if (p['phone'] != '') contact.text = p['phone'];
        area.text = p['area'];
        meeting.text = p['meeting'];
        description.text = p['description'];
        condition = p['condition'];
        category = p['category'];
        existing = List<String>.from(p['photos']);
      });
    } catch (e) {
      if (mounted) setState(() => error = e.toString());
    }
  }

  Future<void> pick() async {
    try {
      final bytes = await Device.photo();
      if (bytes != null && mounted) setState(() => images.add(bytes));
    } on PlatformException catch (e) {
      if (mounted) context.info(e.message ?? 'Imeshindikana kufungua picha.');
    }
  }

  Future<void> save() async {
    if (busy) return;
    if (images.isEmpty && existing.isEmpty) {
      context.info('Weka angalau picha moja.');
      return;
    }
    if (category == null) {
      context.info('Chagua aina ya bidhaa.');
      return;
    }
    if (description.text.trim().isEmpty) {
      context.info('Andika maelezo mafupi ya bidhaa.');
      return;
    }
    if (title.text.trim().isEmpty ||
        area.text.trim().isEmpty ||
        (int.tryParse(price.text) ?? 0) < 1 ||
        (int.tryParse(stock.text) ?? 0) < 1) {
      context.info('Weka jina, bei, idadi na eneo.');
      return;
    }
    setState(() => busy = true);
    final market = context.store;
    try {
      await market.request(
        widget.id == null ? 'business/sell/' : 'business/manage/',
        form: {
          if (widget.id != null) ...{'id': widget.id, 'previous': previous},
          'title': title.text.trim(),
          'description': description.text.trim(),
          'price': price.text,
          'category': category,
          'stock_quantity': stock.text,
          'general_location': area.text.trim(),
          'specific_location': meeting.text.trim(),
          'condition': condition,
          'phone': contact.text.trim(),
        },
        photos: images,
      );
      market.refresh();
      if (mounted) {
        context.info('Bidhaa imehifadhiwa.');
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) context.info(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final waiting = widget.id != null && previous == null;
    final cats = context.market.categories;
    final entries = [
      for (final url in existing) Photo(url, width: 84, height: 84),
      for (final bytes in images)
        Stack(
          children: [
            Image.memory(
              bytes,
              width: 84,
              height: 84,
              fit: BoxFit.cover,
              cacheWidth: 200,
            ),
            Positioned(
              top: 0,
              right: 0,
              child: IconButton.filled(
                tooltip: 'Ondoa picha',
                icon: const Icon(Icons.close, size: 16),
                onPressed: () => setState(() => images.remove(bytes)),
              ),
            ),
          ],
        ),
    ];
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.id == null ? 'Ongeza bidhaa' : 'Hariri bidhaa'),
      ),
      body: waiting
          ? error == null
                ? const Center(child: CircularProgressIndicator())
                : Empty(error!, retry: load)
          : AbsorbPointer(
              absorbing: busy,
              child: ListView(
                padding: const EdgeInsets.all(14),
                children: [
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      if (entries.length < 6)
                        SizedBox(
                          width: 84,
                          height: 84,
                          child: OutlinedButton(
                            onPressed: pick,
                            style: OutlinedButton.styleFrom(
                              padding: EdgeInsets.zero,
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(12),
                              ),
                            ),
                            child: const Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(Icons.add_a_photo_outlined),
                                Text('Picha'),
                              ],
                            ),
                          ),
                        ),
                      for (final entry in entries)
                        ClipRRect(
                          borderRadius: BorderRadius.circular(12),
                          child: entry,
                        ),
                    ],
                  ),
                  gap,
                  field(
                    title,
                    'Jina la bidhaa',
                    hint: 'Mfano, Samsung A15 128 GB',
                  ),
                  gap,
                  Row(
                    children: [
                      Expanded(
                        flex: 2,
                        child: field(
                          price,
                          'Bei (TSh)',
                          type: TextInputType.number,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: field(
                          stock,
                          'Idadi',
                          type: TextInputType.number,
                        ),
                      ),
                    ],
                  ),
                  Wrap(
                    spacing: 8,
                    children: [
                      for (final pair in {
                        'new': 'Mpya',
                        'used': 'Imetumika',
                      }.entries)
                        ChoiceChip(
                          label: Text(pair.value),
                          selected: condition == pair.key,
                          onSelected: (_) =>
                              setState(() => condition = pair.key),
                        ),
                    ],
                  ),
                  gap,
                  Text(
                    category == null
                        ? 'Aina ya bidhaa'
                        : "Aina · ${cats.where((c) => c['id'] == category).firstOrNull?['name'] ?? ''}",
                    style: strong,
                  ),
                  if (cats.isEmpty)
                    const Text(
                      'Hakuna aina za bidhaa kwa sasa. Tafadhali wasiliana na msimamizi.',
                    ),
                  SizedBox(
                    height: 54,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      children: [
                        for (final c in cats)
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: ChoiceChip(
                              label: Text(c['name']),
                              selected: category == c['id'],
                              onSelected: (_) =>
                                  setState(() => category = c['id']),
                            ),
                          ),
                      ],
                    ),
                  ),
                  gap,
                  field(area, 'Eneo', hint: 'Mfano, Kariakoo, Dar es Salaam'),
                  gap,
                  field(
                    meeting,
                    'Sehemu ya kukutana',
                    hint: 'Mfano, karibu na soko',
                  ),
                  gap,
                  if ((context.market.user?['business_phone'] ?? '') == '') ...[
                    field(
                      contact,
                      'Simu ya mawasiliano',
                      type: TextInputType.phone,
                    ),
                    gap,
                  ],
                  field(
                    description,
                    'Maelezo ya bidhaa',
                    lines: 3,
                    type: TextInputType.multiline,
                  ),
                  gap,
                  const Text(
                    'Namba yako ya biashara itaonekana kwa wanunuzi. Malipo ni taslimu wakati wa kukabidhi bidhaa.',
                    style: note,
                  ),
                ],
              ),
            ),
      bottomNavigationBar: waiting
          ? null
          : bottom(
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed: busy ? null : save,
                  child: Text(
                    busy
                        ? 'Inahifadhi…'
                        : widget.id == null
                        ? 'Chapisha bidhaa'
                        : 'Hifadhi mabadiliko',
                  ),
                ),
              ),
            ),
    );
  }
}
