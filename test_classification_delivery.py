"""Delivery-role regressions derived from the first live rules batch.

These fictional descriptions test general grammar, never company-specific
classification overrides. A target, input, part or aspiration is not a product.
"""
import unittest
from datetime import datetime, timezone
from hashlib import sha256

from classification_review_batch import evaluate
from classification_worker import source_ownership
from classification_rules import propose
from company_classification import _bilingual_copyright, validate_proposal


def classify(text):
    company = {'companyId': 'f' * 24, 'name': 'Example Robotics',
               'rootId': 'robotics-automation', 'officialDomains': ['example.com']}
    pages = {'https://example.com/products': {'text': text,
             'finalUrl': 'https://example.com/products'}}
    return validate_proposal(company, propose(company, pages), pages, '2026-12-13T14:00:00Z')


class ReplayPages:
    def __init__(self, pages):
        self.pages = pages

    def page(self, url, _checked_at):
        return dict(self.pages[url])


class DeliveryRoles(unittest.TestCase):
    def test_power_market_catalog_requires_linked_legal_profile_and_own_products(self):
        url, about = 'https://operator.example/news/28', 'https://operator.example/about'
        legal, brand = '北京示例电力科技有限公司', '示例电力'
        footer = '\n© 示例电力 Example Energy. All rights reserved.\n京ICP备2026012345号'
        quote = ('底层是示例电力以电力交易垂域模型为核心的体系。'
                 '这些能力已落地为“驭电台”交易智能体、“易电台”智能量化交易系统。')
        company = {'companyId': '4' * 24, 'name': brand, 'registeredName': legal, 'rootId': 'ai'}
        products = [dict(url=url, publisherUrl=about, publisherBrand='示例电力 Example Energy',
                         productName=name, quote=quote, rootId='ai', group='应用软件与智能体', direction='工程与行业软件')
                    for name in ('驭电台', '易电台')]
        profile = legal + '\nCompany Profile\n公司简介\n公司介绍' + footer
        article = legal + '\n' + quote + footer
        pages = {url: {'text': article, 'finalUrl':url, 'links':[{'text':'公司介绍','url':about}]},
                 about: {'text':profile, 'finalUrl':about}}
        args = ({'products':products}, {'company':company}, {'namesakes':['同名档']},
                ReplayPages(pages), datetime.now(timezone.utc))
        accepted = evaluate(*args)
        self.assertEqual({row['productName'] for row in accepted['products'] if row['pathVerified']}, {'驭电台','易电台'})
        self.assertEqual(len({row['id'] for row in accepted['products']}), 2)
        pages[about]['text'] = profile.replace('2026012345', '2026010345')
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)
        pages[about]['text'] = profile
        other_quote = quote.replace('底层是示例电力', '底层是合作伙伴')
        pages[url]['text'] = article.replace(quote, other_quote)
        for row in products:
            row['quote'] = other_quote
        with self.assertRaisesRegex(ValueError, 'taxonomy_gap|evidence_gap'):
            evaluate(*args)

    def test_named_industrial_products_need_the_registered_footer_and_remain_independent(self):
        maker = '示例智达机器人科技有限公司'
        company = {'companyId': '3' * 24, 'name': '示例智达', 'registeredName': maker, 'rootId': 'robotics-automation'}
        products = [
            {'rootId': 'robotics-automation', 'group': '机器人整机', 'direction': '仓储搬运机器人',
             'productName': '载运', 'quote': '载运智能物流机器人面向集装箱与厢式货车'},
            {'rootId': 'robotics-automation', 'group': '机器人整机', 'direction': '工业喷涂机器人',
             'productName': '涂彩', 'quote': '涂彩具身智能喷涂机器人'},
        ]
        pages = {}
        for row, path in zip(products, ('logistics', 'coating')):
            url = 'https://maker.example/products/' + path
            row['url'] = url
            pages[url] = {'finalUrl': url, 'text': row['quote'] + '\n© 2026 Example Robots. All rights reserved.\n' + maker}
        args = ({'products': products}, {'company': company}, {}, ReplayPages(pages), datetime.now(timezone.utc))
        approved = evaluate(*args)
        self.assertEqual({(p['productName'], p['direction']) for p in approved['products']},
                         {('载运', '仓储搬运机器人'), ('涂彩', '工业喷涂机器人')})
        pages[products[1]['url']]['text'] += '\n第三方机器人有限公司'
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)

    def test_fixed_delivery_requires_legal_footer_and_named_product_spec(self):
        name, company_name = 'Velo 5', '示例移动机器人有限公司'
        company = {'companyId': '2' * 24, 'name': '示例科技', 'registeredName': company_name,
                   'rootId': 'robotics-automation'}
        url = 'https://robot.example/cn/products/velo'
        quote = 'Velo 5 在3D空间中的移动能力支持室内递送。机器人室内最大速度2m/S。'
        footers = ['Velo © 2025 All rights reserved 示例移动机器人有限公司-沪ICP备16025051号.',
                   '示例移动机器人有限公司 2026 版权所有']
        product = {'url': url, 'productName': name, 'rootId': 'robotics-automation',
                   'group': '机器人整机', 'direction': '移动机器人', 'quote': quote}
        for footer in footers:
            for location, heading, owner, status in [
                    (url, name, footer, 'verified'),
                    (url, name, footer.replace(company_name, '另一个移动机器人有限公司'), 'identity'),
                    (url, 'Velo 6', footer, 'path'),
                    (url.replace('/products/', '/blog/'), name, footer, 'path')]:
                with self.subTest(status=status, location=location, heading=heading):
                    pages = {location: {'finalUrl': location, 'text': '\n'.join((heading, quote, owner))}}
                    row = {**product, 'url': location}
                    args = ({'products': [row]}, {'company': company}, {}, ReplayPages(pages), datetime.now(timezone.utc))
                    if status == 'verified':
                        self.assertEqual(evaluate(*args)['status'], 'verified')
                    else:
                        message = 'Publisher identity is unproven' if status == 'identity' else 'taxonomy_gap'
                        with self.assertRaisesRegex(ValueError, message):
                            evaluate(*args)

    def test_about_brand_can_only_bind_its_named_product_and_matching_registration(self):
        url, about = 'https://studio.example/book/', 'https://studio.example/about/'
        legal, brand, name = '示例音频创作科技有限公司', '示例音频', '听录工坊'
        footer = '©2025 示例音频 京ICP备19020799号'
        quote = '听录工坊AIGC长音频数字内容生产开放平台'
        intro = f'{legal}（以下简称为“{brand}”）成立于2019年。'
        product_line = f'基于自主研发的技术，{brand}向客户提供{name}数字内容生产开放平台等产品线。'
        company = {'companyId': '1' * 24, 'name': '示例创作', 'registeredName': legal, 'rootId': 'ai'}
        row = {'url': url, 'publisherUrl': about, 'publisherBrand': brand, 'productName': name,
               'rootId': 'ai', 'group': '应用软件与智能体', 'direction': '内容创作工具', 'quote': quote}
        pages = {url: {'finalUrl': url, 'text': quote + '\n' + footer}, about: {'finalUrl': about}}
        for lines, approved in [([intro, product_line, footer], True),
                                ([intro, product_line.replace(name, '其他工作台'), footer], False),
                                ([intro, product_line, footer.replace('19020799', '19020530')], False),
                                ([intro.replace(legal, '另一个研发机构有限公司'), product_line, footer], False)]:
            with self.subTest(approved=approved, lines=lines):
                pages[about]['text'] = '\n'.join(lines)
                args = ({'products': [row]}, {'company': company}, {}, ReplayPages(pages), datetime.now(timezone.utc))
                if approved:
                    self.assertEqual(evaluate(*args)['status'], 'verified')
                else:
                    with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
                        evaluate(*args)

    def test_named_robot_definition_needs_a_first_party_product_introduction(self):
        url = 'https://robot.example/'
        company = {'companyId': 'a' * 24, 'name': 'Example Robotics',
                   'rootId': 'robotics-automation', 'officialDomains': ['robot.example']}
        quote = 'Nova is a two-armed humanoid robot on wheels, built for grocery stores.'
        product = {'productName': 'Nova', 'direction': '人形机器人', 'group': '机器人整机',
                   'evidenceRefs': ['source']}
        evidence = {'id': 'source', 'url': url, 'quote': quote, 'subjectQuote': quote}
        for title, location, approved in [('Meet Nova, your night shift robot', url, True),
                                           ('A customer uses Nova', url, False),
                                           ('Meet Nova, your night shift robot', url + 'blog/compare', False)]:
            with self.subTest(title=title, location=location):
                evidence['url'] = location
                pages = {location: {'text': title + '\n' + quote, 'finalUrl': location}}
                result = validate_proposal(company, {'products': [product], 'evidence': [evidence]},
                                           pages, '2026-12-14T04:00:00Z')
                self.assertEqual(result['status'] == 'verified', approved)

    def test_bilingual_footer_requires_the_same_registration(self):
        company = {'registeredName': '示例机器人科技有限公司'}
        legal = '版权所有 © 示例机器人科技有限公司'
        for english_number, match in [('2025123456', legal), ('2025123999', '')]:
            text = f'{legal}\n沪ICP备2025123456号\n© 2026 Example Robotics. Shanghai ICP Record No.{english_number}'
            self.assertEqual(_bilingual_copyright({'text':text}, company), match)

    def test_documentation_can_link_an_explicit_same_host_operator(self):
        url, legal = 'https://docs.example/api-reference', 'https://docs.example/privacy-policy'
        company = {'companyId': 'b' * 24, 'name': 'PaperKit文档', 'registeredName': '示例文档科技有限公司',
                   'rootId': 'ai'}
        quote = 'PaperKit 文档智能解析 API 基础信息'
        pages = {
            url: {'finalUrl': url, 'text': quote,
                  'organizations': [{'name': 'PaperKit 文档', 'url': url, 'role': 'publisher'}]},
            legal: {'finalUrl': legal, 'text': '示例文档科技有限公司（以下简称本公司）系PaperKit文档解析产品的运营者。'},
        }

        class Fetcher:
            def page(self, location, checked_at):
                return dict(pages[location])

        row = {'url': url, 'productName': 'PaperKit', 'rootId': 'ai', 'group': '数据与评测',
               'direction': '文档解析与结构化', 'quote': quote, 'publisherUrl': legal}
        args = ({'products': [row]}, {'company': company}, {}, Fetcher(), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        row['publisherUrl'] = 'https://other.example/privacy-policy'
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)
        row['publisherUrl'] = legal
        pages[legal]['text'] = '竞争者科技有限公司系PaperKit文档解析产品的运营者。'
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)

    def test_brand_footer_requires_a_policy_linking_the_operator_and_host(self):
        url = 'https://robot.example/products/c7'
        legal = 'https://robot.example/privacy-policy'
        company = {'companyId': 'c' * 24, 'name':'示例机器人',
                   'registeredName': '深圳示例机器人科技有限公司','rootId':'robotics-automation'}
        quote = 'C7 系列协作机器人'
        product = {'url':url, 'productName':'C7 系列','rootId':'robotics-automation',
                   'group':'机器人整机','direction':'协作机器人','quote':quote,
                   'publisherUrl':legal,'publisherBrand':'ExampleBot'}
        pages = {
            url: {'text':quote+'\n© 2026 ExampleBot All Rights Reserved.', 'finalUrl':url},
            legal: {'text':'深圳示例机器人科技有限公司承诺保护用户信息。您在使用我们的网站时，如：robot.example。',
                    'finalUrl':legal}
        }

        class Fetcher:
            def page(self, location, checked_at):
                return dict(pages[location])

        args = ({'products':[product]}, {'company':company}, {}, Fetcher(), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        pages[legal]['text'] = pages[legal]['text'].replace('robot.example','robot.example.other')
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)

    def test_split_copyright_footer_requires_the_exact_company(self):
        url = 'https://robot.example/products/m7'
        company = {'companyId':'d'*24, 'registeredName':'深圳示例机器人科技有限公司'}
        for legal, expected in [('深圳示例机器人科技有限公司','official'),
                                ('深圳其他机器人科技有限公司','third_party')]:
            page = {'text':f'M7 在线式视觉点胶机\n版权所有\n2026 {legal}.', 'finalUrl':url}
            self.assertEqual(source_ownership(company,page,url)['kind'], expected)

    def test_application_name_in_its_own_agreement_binds_the_operator(self):
        url = 'https://apps.example/protocol/user_agreement.html'
        name = '示例陪伴'
        legal = '深圳示例科技有限公司'
        quote = '示例陪伴在提供虚拟AI连结、对话等服务时'
        page = {'finalUrl': url, 'text': name + '用户协议\n' + '本产品或服务运营方' + legal
                + '（以下称公司）之间关于使用本应用订立的协议。\n' + quote}
        company = {'companyId': 'a' * 24, 'name': '示例科技', 'registeredName': legal}
        row = {'url': url, 'productName': name, 'rootId': 'ai', 'group': '应用软件与智能体',
               'direction': '陪伴应用', 'quote': quote}
        fetcher = ReplayPages({url: page})
        args = ({'products': [row]}, {'company': company}, {}, fetcher, datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['products'][0]['stage'], '未明确')
        page['text'] = page['text'].replace(legal, '南京示例科技有限公司')
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)

    def test_app_store_requires_exact_metadata_owner_and_public_listing_quote(self):
        url = 'https://apps.apple.com/cn/app/sample/id123456789'
        legal = '上海示例科技有限公司'
        listing = 'Meridian｜金融机构的AI投研工作台'
        page = {'finalUrl': url, 'text': listing + '\n评分及评论\n其他功能\n信息\n'
                '提供者 Sample Inc.\n名称或姓名\nSample Inc.\n\n版权 © ' + legal}
        company = {'companyId': 'b' * 24, 'name': '示例科技', 'registeredName': legal}
        row = {'url': url, 'productName': 'Meridian', 'rootId': 'finance', 'group': '金融数据与软件',
               'direction': '金融软件', 'quote': listing, 'storeListing': True}
        args = ({'products': [row]}, {'company': company}, {}, ReplayPages({url: page}), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        page['text'] = page['text'].replace(legal, '南京示例科技有限公司')
        with self.assertRaisesRegex(ValueError, 'developer or listing description'):
            evaluate(*args)
        page['text'] = page['text'].replace('南京示例科技有限公司', legal)
        page['text'] = page['text'].replace(listing + '\n评分及评论', '评分及评论\n' + listing)
        with self.assertRaisesRegex(ValueError, 'developer or listing description'):
            evaluate(*args)

    def test_company_link_binds_an_explicitly_owned_brand_domain(self):
        origin = 'https://maker.example/'
        url = 'https://brand.example/products/nova-x1'
        quote = 'Nova X1 is an AI companion robot.'
        legal = '深圳示例智能有限公司'
        company = {'companyId': 'c' * 24, 'name': '示例智能', 'registeredName': legal}
        link = {'text': 'Explore Nova', 'context': 'Our products Explore Nova',
                'url': 'https://brand.example/', 'navigation': False}
        pages = {
            origin: {'finalUrl': origin, 'text': '公司介绍\n© ' + legal, 'links': [link]},
            url: {'finalUrl': url, 'text': 'Nova X1 - Household Companion\n' + quote + '\nNova © 2026'},
        }
        row = {'url': url, 'productName': 'Nova X1', 'rootId': 'robotics-automation', 'group': '机器人整机',
               'direction': '陪伴机器人', 'quote': quote, 'makerUrl': origin, 'productBrand': 'Nova'}
        args = ({'products': [row]}, {'company': company}, {}, ReplayPages(pages), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        link['context'] = 'Partner research Nova'
        with self.assertRaisesRegex(ValueError, 'Manufacturer does not link'):
            evaluate(*args)

    def test_manufacturer_manual_requires_matching_product_domain_and_unchanged_bytes(self):
        url = 'https://maker.example/products/nova'
        legal = '深圳示例智能有限公司'
        body = b'%PDF-1.4 fixed manufacturer manual'
        manual = {'url': 'https://expo.example/manual.pdf', 'manufacturer': legal, 'domain': 'maker.example',
                  'productName': 'Nova', 'sha256': sha256(body).hexdigest()}
        quote = 'Nova Full-Size Bipedal Humanoid Robot'
        row = {'url': url, 'productName': 'Nova', 'rootId': 'robotics-automation', 'group': '机器人整机',
               'direction': '人形机器人', 'quote': quote, 'publisherManual': manual}
        company = {'companyId': 'd' * 24, 'name': '示例智能', 'registeredName': legal}
        fetcher = ReplayPages({url: {'finalUrl': url, 'text': quote + '\n© Nova 2026'}})
        fetcher.raw = lambda *_args, **_kwargs: (manual['url'], {'content-type': 'application/pdf'}, body)
        args = ({'products': [row]}, {'company': company}, {}, fetcher, datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        manual['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'manual changed'):
            evaluate(*args)
        manual['domain'] = 'another.example'
        with self.assertRaisesRegex(ValueError, 'does not identify'):
            evaluate(*args)

    def test_month_only_historical_release_is_separate_from_product_evidence(self):
        product = 'https://maker.example/product'
        timeline = 'https://maker.example/timeline'
        legal = '上海示例科技有限公司'
        names = {'companyId': 'e' * 24, 'name': '示例科技', 'registeredName': legal}
        quote = '听语盒是由示例科技开发的语音转文字软件'
        release = '2020.07 听语盒 Android 正式发布'
        pages = {product: {'finalUrl': product, 'text': quote + '\n© ' + legal},
                 timeline: {'finalUrl': timeline, 'text': release + '\n© ' + legal}}
        stage = {'stage': '已发布', 'quote': release, 'url': timeline}
        row = {'url': product, 'productName': '听语盒', 'rootId': 'ai', 'group': '应用软件与智能体',
               'direction': '语音工具', 'quote': quote, 'stageSource': stage}
        args = ({'products': [row]}, {'company': names}, {}, ReplayPages(pages), datetime.now(timezone.utc))
        result = evaluate(*args)
        self.assertEqual(result['products'][0]['stage'], '已发布')
        self.assertFalse(any(e['publishedOn'] for e in result['evidence']))
        stage['quote'] = '2020.07 其他产品 Android 正式发布'
        with self.assertRaisesRegex(ValueError, 'different product'):
            evaluate(*args)

    def test_localized_product_faq_can_bind_a_named_energy_planning_platform(self):
        url = 'https://energy.example/en-gb/product/residential/'
        name = 'Meridian 360° Household'
        quote = name + ' is an all-in-one software platform for planning, selling, and installing renewable energy systems'
        company = {'companyId': 'a' * 24, 'name': 'Meridian GmbH'}
        page = {'finalUrl': url, 'text': 'What is ' + name + '?\n' + quote
                + '\nCopyright © 2026 / Meridian GmbH / All rights reserved.'}
        row = {'url': url, 'productName': name, 'rootId': 'software-enterprise',
               'group': '管理与行业软件', 'direction': '可再生能源项目软件', 'quote': quote}
        args = ({'products': [row]}, {'company': company}, {}, ReplayPages({url: page}), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['products'][0]['productName'], name)
        page['text'] = page['text'].replace('What is ' + name, 'What is a different product')
        with self.assertRaisesRegex(ValueError, '行业路径'):
            evaluate(*args)

    def test_legal_name_and_company_contact_must_agree_on_an_identity_page(self):
        url = 'https://tooling.example/products/s7'
        profile = 'https://tooling.example/about.html'
        quote = '二指平行气爪 S7'
        legal = '上海示例工具有限公司'
        pages = {
            url: {'text': quote + '\n© 2026 示例工具 All rights reserved.', 'finalUrl': url},
            profile: {'text': legal + '（简称示例）成立于2016年。\n邮箱：info@tooling.example',
                      'finalUrl': profile},
        }
        company = {'companyId': 'b' * 24, 'name': '示例精工', 'registeredName': legal}
        row = {'url': url, 'publisherUrl': profile, 'publisherBrand': '示例工具',
               'rootId': 'robotics-automation', 'group': '核心零部件', 'direction': '末端执行器',
               'productName': 'S7', 'quote': quote}
        args = ({'products': [row]}, {'company': company}, {}, ReplayPages(pages), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        pages[profile]['text'] = pages[profile]['text'].replace('@tooling.example', '@tooling.example.invalid')
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)

    def test_named_early_booking_is_not_accepted_as_a_release(self):
        url = 'https://orchard.example/services/'
        quote = 'Book Meridian 2400 Pollination Platform'
        notice = 'Meridian 2400 Early Booking'
        page = {'finalUrl': url, 'text': quote + '\n' + notice
                + '\n© All rights reserved to Orchard Tools Ltd 2026'}
        company = {'companyId': 'c' * 24, 'name': 'Orchard Tools', 'registeredName': 'Orchard Tools Ltd'}
        stage = {'url': url, 'quote': notice, 'stage': '预订'}
        row = {'url': url, 'productName': 'Meridian 2400', 'rootId': 'agriculture-food',
               'group': '农资与装备', 'direction': '农业设备', 'quote': quote, 'stageSource': stage}
        args = ({'products': [row]}, {'company': company}, {}, ReplayPages({url: page}), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['products'][0]['stage'], '预订')
        stage['stage'] = '已发布'
        with self.assertRaisesRegex(ValueError, 'lifecycle is unproven'):
            evaluate(*args)

    def test_service_terms_need_the_operator_as_a_contracting_party(self):
        url = 'https://software.example/terms'
        legal = '深圳示例科技有限公司'
        quote = '星桥是一款AI驱动的个人智能伴侣平台'
        page = {'finalUrl': url, 'text': '星桥 用户服务协议\n适用主体：' + legal + '\n本协议缔约双方为平台用户与'
                + legal + '。\n' + quote}
        company = {'companyId': 'd' * 24, 'name': '示例', 'registeredName': legal}
        row = {'url': url, 'productName': '星桥', 'rootId': 'ai', 'group': '应用软件与智能体',
               'direction': '个人助手与智能体', 'quote': quote}
        args = ({'products': [row]}, {'company': company}, {}, ReplayPages({url: page}), datetime.now(timezone.utc))
        self.assertEqual(evaluate(*args)['status'], 'verified')
        page['text'] = page['text'].replace('双方为平台用户与' + legal, '双方为平台用户与深圳另一科技有限公司')
        with self.assertRaisesRegex(ValueError, 'Publisher identity is unproven'):
            evaluate(*args)

    def test_target_inputs_parts_and_aspirations_are_not_delivered_products(self):
        cases = (
            ('我们推出SenseGlove，面向灵巧手的数据采集手套。', {'灵巧手', '末端执行器'}),
            ('我们发布双灵巧手通用模型和全栈系统 MotionCore。', {'灵巧手', '末端执行器'}),
            ('我们研发灵巧手通用操作策略。', {'灵巧手', '末端执行器'}),
            ('我们持续扩大数据规模，完善“采集—训练—部署”的循环。', {'大数据'}),
            ('我们的人形机器人从核心关节模组到整机全自研。', {'机器人关节模组', '关节模组'}),
            ('我们发布R2人形机器人，核心关节模组由内部团队自研。', {'机器人关节模组', '关节模组'}),
            ('We hope to build world models for robots in the future.', {'世界模型', '具身世界模型'}),
            ('我们将与合作伙伴联合研发灵巧手，计划用于下一代机器人。', {'灵巧手', '末端执行器'}),
        )
        for text, forbidden in cases:
            with self.subTest(text=text):
                result = classify(text)
                self.assertFalse(forbidden & {p['direction'] for p in result['products']}, result)
                self.assertFalse(any('训练—部署' in p.get('productName', '') for p in result['products']))

    def test_clear_current_products_remain_recognizable(self):
        result = classify('我们正式推出G0 Plus——一款人形机器人，面向工业场景。')
        self.assertIn(result['status'], {'verified', 'multi_business'}, result)
        self.assertTrue(any(p['productName'] == 'G0 Plus' and p['direction'] == '人形机器人'
                            for p in result['products']), result)
        result = classify('我们向客户销售机器人关节模组。')
        self.assertTrue(any(p['direction'] == '机器人关节模组' for p in result['products']), result)


class OfficialCaptureTest(unittest.TestCase):
    def test_only_recent_same_url_capture_is_allowed_after_a_connection_timeout(self):
        from datetime import datetime, timezone
        from unittest.mock import Mock
        from classification_review_batch import read_reviewed_product_page
        from classification_worker import FetchError

        now = datetime(2026, 12, 15, 3, tzinfo=timezone.utc)
        company_id = '59e8a21a50369b9ed14f1b61'
        url = 'https://www.yunzhou-tech.com/info/368.html'
        quote = 'ME120 测量无人船'
        capture = {'url': url, 'retrievedAt': '2026-12-15T02:55:37Z',
                   'text': quote + '\n版权所有：甲科技有限公司', 'htmlSha256': 'a' * 64}
        row = {'url': url, 'productName': 'ME120', 'quote': quote, 'officialSourceCapture': capture}
        fetcher = Mock()
        fresh = {'text': 'The current public response has changed.'}
        fetcher.page.return_value = fresh
        self.assertIs(read_reviewed_product_page(company_id, row, fetcher, now), fresh)
        fetcher.page.side_effect = FetchError('source connection failed: TimeoutError')
        restored = read_reviewed_product_page(company_id, row, fetcher, now)
        self.assertEqual(restored['retrievedAt'], capture['retrievedAt'])
        self.assertEqual(restored['sourceCaptureSha256'], capture['htmlSha256'])
        for update in [dict(url='https://other.example/product'), dict(text='unrelated'),
                       dict(retrievedAt='2026-12-13T02:55:37Z')]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                read_reviewed_product_page(company_id, row | {'officialSourceCapture': capture | update}, fetcher, now)
        with self.assertRaisesRegex(FetchError, 'TimeoutError'):
            read_reviewed_product_page('5920d4e7ebe9209465ebd0e5', row, fetcher, now)
        for status in (403, 404, 429):
            fetcher.page.side_effect = FetchError(f'source HTTP {status}')
            with self.subTest(status=status), self.assertRaises(FetchError):
                read_reviewed_product_page(company_id, row, fetcher, now)


if __name__ == '__main__':
    unittest.main()
