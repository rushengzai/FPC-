"""内置官方库，字典取自公司 MI 模板的原始下拉数据源。"""

from __future__ import annotations

from .models import OFFICIAL_CATALOGS, TemplateSchema, normalize_record


LIBRARY_VERSION = "seed-1.0"
GENERIC_LIBRARY_VERSION = "generic-seed-1.0"
PACK_LABEL_REMARK = "合格标签可手写"


def _material_type(key, name, order, *, multiple=True, default_count=0, lot=False,
                   operation="", single_file="", file_pattern="", orientation="",
                   pi_ad="", panel="", usage="", third_steps=()):
    return normalize_record("material_types", {
        "key": key, "name": name, "sort_order": order, "allow_multiple": multiple,
        "default_count": default_count, "has_lot_card": lot, "default_third_op": operation,
        "default_single_file": single_file, "default_file_pattern": file_pattern,
        "default_orientation": orientation, "default_pi_ad": pi_ad,
        "default_panel_size": panel, "default_unit_usage": usage,
        "default_third_steps": [
            {"op_type": op, "file_or_mold": file, "orientation": face}
            for op, file, face in third_steps
        ],
    })


_AUX_SIZE = {"panel": "250*255mm=18条", "usage": "一张板共需4条"}
MATERIAL_TYPES = [
    _material_type("soft_board", "软板", 10, multiple=False, default_count=1,
                   panel="000*000mm", usage="216PCS/PNL"),
    _material_type("top_coverlay", "顶层覆盖膜", 20, lot=True, operation="激光",
                   single_file="CT.DXF", file_pattern="CT-{n}.DXF", orientation="膜面朝上",
                   pi_ad="12.5/15UM"),
    _material_type("bottom_coverlay", "底层覆盖膜", 30, lot=True, operation="激光",
                   single_file="CB.DXF", file_pattern="CB-{n}.DXF", orientation="膜面朝上",
                   pi_ad="12.5/15UM"),
    _material_type("pi_stiffener", "PI补强", 40, lot=True, operation="激光",
                   single_file="PI.DXF", file_pattern="PI-{n}.DXF", orientation="PI面向上",
                   **_AUX_SIZE),
    _material_type("pure_adhesive", "纯胶", 50, lot=True, operation="切割",
                   single_file="AD", file_pattern="AD-{n}", **_AUX_SIZE),
    _material_type("emi_film", "电磁膜", 60, lot=True, operation="切割",
                   single_file="YM", file_pattern="YM-{n}", orientation="易撕面向下",
                   **_AUX_SIZE),
    _material_type("steel_stiffener", "钢片补强", 70, panel="外购", usage="一张板共需216PCS"),
    _material_type("fr4_stiffener", "FR4补强+纯胶", 80, lot=True, **_AUX_SIZE, third_steps=(
        ("钻孔", "FR4.DRL", "FR4面向下"),
        ("激光", "FR4.DXF", "FR4面向上"),
        ("锣板", "FR4.DXF", "FR4面向上"),
    )),
    _material_type("double_sided_tape", "双面胶", 90, lot=True, operation="切割",
                   single_file="A", file_pattern="A-{n}", orientation="易撕面向下",
                   **_AUX_SIZE),
    _material_type("spring_contact", "弹片", 100, panel="外购", usage="一张板共需4条"),
    _material_type("high_temp_tape", "黄色高温胶", 110, lot=True, operation="切割",
                   single_file="GWJ", file_pattern="GWJ-{n}", **_AUX_SIZE),
    _material_type("blister_tray", "黑色吸塑盒", 120, panel="外购"),
    _material_type("protective_film", "微粘膜", 130, panel="250*200=10PCS", usage="1张/216PCS"),
    _material_type("uv_adhesive", "白色透明UV胶", 140, panel="外购"),
]

# MI 表下拉范围与当前模板样例，按物料类别保留首次出现的材料型号。
_MATERIAL_NAMES = {'soft_board': ['新高一对半双面无胶电解铜 AS2L-AD250PL1 (钟渊PI 日矿铜）61UM',
                '新高一对1/3双面无胶电解 AS2L-AD25TPG1(钟渊PI 盈华铜） 49UM',
                '新高半对半单面有胶压延ASL-FS0120IU1（钟渊PI 日矿铜）43UM',
                '新高一对半单面有胶压延 ASL-FS1200IU1 钟渊PI 日矿铜 61UM',
                '新高一对半单面有胶电解 ASL-FS1200NF1(SKC PI 江铜）61UM 暂停使用',
                '新高半对1/3单面无胶电解铜 AS2L-AS13TFG1 自制PI 盈华铜24.5UM',
                '新高半对1/3单面无胶压延铜 AS2L-AS13TT1 自制PI 日矿铜24.5UM',
                '新高一对半双面有胶红化电解铜 ASL-FD1200NF1(SKC PI 江铜）101UM',
                '新高一对半双面有胶压延铜 ASL-FD1200NA1(SKC搭配奥博特）101UM',
                '新高一对半双面有胶压延铜 ASL- FD1200IU1(钟渊PI 日矿铜）101UM',
                '新高一对一单面有胶电解ASL-FS1201NF1(SKC PI 江铜） 80UM',
                '新高一对一单面有胶压延铜ASL-FS1201IE1 钟渊PI 日矿铜 80UM',
                '新高0.8对三分之一无胶电解 AS2L-AD20TPX1 钟渊PI 日矿铜 44UM',
                '新高半对半双面无胶压延 AS2L-AD13PU1 (钟渊PI 日矿铜） 48.5UM',
                '新高半对1/3双面无胶电解 AS2L-AD13TPL1 (钟渊PI 日矿铜） 36.5UM',
                '新高半对半双面有胶电解ASL-FD0120NF1(钟渊PI 江铜） 74.5UM',
                '新高半对1/3双面无胶压延 AS2L-AD13TPA1 (钟渊PI 奥佰特铜） 36.5UM',
                '新高半对半双面有胶黑化电解ASL-FD0120NZ1(钟渊PI 江铜） 74.5UM',
                '新高一对一单面无㬵电解 AS2L-AS251FN1 (钟渊PI 江铜） 60UM',
                '新高一对一双面无㬵压廷 AS2L-AD251PA1 (钟渊PI 奥博特铜） 95UM',
                '新高半对半有双面有胶压延 ASL-FD0120NA1 SKC PI 奥博特铜 74.5UM',
                '新高一对半单面无胶电解铜 AS2L-AS250FN1 (钟渊PI 江铜）43UM',
                '新高一对一双面有胶压延铜 ASL-FD1201IE1 钟渊PI 日矿铜 135UM',
                '新高一对一双面有胶压延铜 ASL-FD1201NA1 SKCPI 奥博特铜 135UM',
                '新高半对半双面无胶压延 AS2L-AD130PA1 (钟渊 PI 奥博特铜） 48.5UM',
                '新高一对一双面无㬵电解 AS2L-AD251PG1 (钟渊PI 盈华铜） 95UM',
                '新高半对1/3双面有胶黑化电解(12UM胶)ASL-FD012TNZ1 (SKC PI 江铜）61.5UM',
                '新高一对半双面无胶电解铜 (铜25UM) AS2L-AD25MPS1 (钟渊PI 江铜）75UM',
                '新高半对半双面无胶材电解 AS2L-AD130PL1 48.5UM',
                '新高二对二双面有胶电解 ASL-FD1202NS1；SkC搭配盈华 205UM',
                '新高半对1/3双面有胶电解(12UM胶)ASL-FD012TNF1(SKCPI 江铜 61.5UM）',
                '新高一对1/3单面无胶电解铜 AS2L -AS25TFN1 37UM',
                '新高半对1/3双面有胶压延(12UM胶)ASL-FD012TIA1(SKCPI 奥博特铜 61.5UM）',
                '新高1OZ纯铜泊BHY-82F-T1OZRA1 35UM',
                '新高一对1/3双面无胶电解 AS2L-AD25TPS2 500宽幅 (钟渊PI 三井铜） 49UM',
                '新高半对半单面无胶电解 AS2L-AS130FN1 30.5UM',
                '新高一对1/3双面无胶电解 AS2L-AD25TPS1 (钟渊PI 三井铜） 49UM',
                '新高一对半单面无胶压延 AS2L-AS250FB1 自制PI+福田铜 43UM',
                '新高一对1/3双面无胶电解 AS2L-AD25TPG0-260 (260宽幅） 钟渊PI +盈华铜 49UM',
                '新高18UM纯铜箔电解铜 JXEFL HOZ ED1',
                '新高1/3OZ纯铜泊JXEFL 1/30Z ED1 12UM',
                '新高 二对一双面无胶电解AS2L-AD501PG1 (钟渊PI 盈华铜） 120UM',
                '新高1/2OZ纯铜泊 BHY-22BT HOZ RA1 压延 18UM',
                '新高1/2OZ纯铜泊 JXEFL HOZ ED1 电解 18UM',
                '新高二对半双面无胶压延AS2L-AD500PA1（钟渊+奥博特）85UM',
                '新高一对1/3双面无胶电解 AS2L-AD25TPL1-G 49UM 涨缩小',
                '新高二对一双面无胶压延 AS2L-AD501BE1，宇部PI+日矿压延 120UM',
                '新高一对半双面无㬵压廷 AS2L-AD250PA1(钟渊PI 奥博特铜） 61UM',
                '新高一对1/3双面无㬵压廷 AS2L-AD25TPA1(钟渊PI 奥博特铜）49UM',
                '新高一对1/3双面无胶电解 AS2L-AD25TPY1(钟渊PI 达创铜） 49UM',
                '新高二对半双面无胶电解AS2L-AD500PG1（钟渊PI搭配盈华铜）85UM',
                '新高一对二双面无胶压延 AS2LAD252BA1 宇部PI搭配奥博特压延 165UM',
                '新高一对1/3单面无胶压延 AS2L-AS25TFB1 自制PI，福田铜 37UM',
                '新高二对1/3双面无胶压延铜AS2L-AD50TPA1（钟渊+奥博特）74um',
                '新高一对1/3双面无胶压延 AS2L-AD25TBU1 49UM 宇部PI搭配日矿压延 针对涨缩有要求客户',
                '优钛一对三分之一无胶电解YTKDE1003JW51 TPI巨先+盈华铜 49UM',
                '优钛一对半双面无胶压延 YTKDR1005EQ61 (杜邦 PI 奥博特铜）61UM',
                '优钛半对半双面无胶压延 YTKDR0505DQ61 (杜邦 PI 奥博特铜） 48.5UM',
                '优钛一对一双面无㬵压廷 YTKDR1010EQ61 (杜邦PI 奥博特铜） 95UM',
                '优钛一对1/3双面无㬵压廷 YTKDR1003EQ61 (杜邦PI 奥博特铜） 49UM',
                '优钛一对1/3双面无㬵电解 YTKDE1003DW51 (TPI 巨先+盈华铜） 49UM',
                '优泰一对一单面无胶电解 YTNSE1010KJ11 60UM',
                '优钛一对半双面无胶电解 YTKDE1005JW51 （ PI巨先+盈华铜 ） 61UM',
                '优钛一对三分之一无胶电解YTKDE1003JW52 TPI巨先+盈华铜 49UM 260宽幅',
                '优钛 0.8对三分之一无胶电解 YTKDE0803JW51 （ PI巨先+盈华铜 ） 44UM',
                '优钛一对二双面无胶压延 YTKDR1020JQ61 巨先PI+奥博特压延铜 165UM',
                '优钛二对二双面无胶压延 YTKDR2020TQ61 巨先pi+奥博特铜190UM',
                '优钛二对一双面无胶压延 YTKDR2010JQ61巨先PI+奥博特压延铜 120UM',
                '优钛二对半无胶电解 YTKDE2005JW51 TPI巨先+盈华铜 85UM',
                '台虹一对三分之一无胶电解 2FPDE1003MW 49UM',
                '台虹一对半单面无胶压延2LPSR1005JY 自制PI，日矿压延铜 43UM',
                '台虹一对1/3双面无胶压延 2FPDR1003JA （自制PI 日矿高延展铜）49UM',
                '台虹半对1/3单面无胶压延铜 2LPSR0503JCV 自制PI 日矿铜24.5UM',
                '台虹一对1/3双面无胶压延铜 2UPDR1003JA 宇部PI 49UM',
                '台虹一对1.5单面无胶压延 2LPSR1015JD500 （50铜）钟渊pi，日旷的铜 75UM 500宽幅',
                '富邦一对一双面有胶红化电解 FBKY-252035DE 梅州铜+钟渊PI 135UM',
                '富邦半对1/3双面有胶电解FBKY-121312DE SKCPI 江铜 61.5UM',
                '富邦半对半双面有胶电解FB-121318DE SKC PI江铜 74.5UM',
                '富邦一对半双面有胶电解FBKY-252018DE SKCPI 江铜 101UM',
                '富邦一对半单面有胶电解 FBKY-252018SE SKC PI江铜 63UM',
                '富邦一对一单面有胶电解 FBFY-252035SE SKC PI，江铜 80UM',
                '富邦一对1/3双面有胶电解 FBKY251312DE 75UM',
                '富邦半对半单面有胶电解 FBFY-121318SE SKC pi，盈华铜 44UM',
                '富邦一对半双面有胶压延FBKA-252018DR SKC和奥博特 101UM',
                '富邦半对半双面有胶压延FBKA-121318DR SKC和奥博特 74.5UM',
                '富邦一对一双面有胶压延FBKA-252035DR SKC和奥博特 135UM',
                '富邦一对半单面有胶压延FBKA-252018SR 菲玛特和奥博特 63UM',
                '富邦一对一单面有胶压延FBKA-252035SR 菲玛特和奥博特 80UM',
                '生益一对一单面有㬵压廷 SF305 103520SRN250A LGB 80UM',
                '生益一对半单面有胶压延 SF305 101820SRN250A LKN(SKCKOLON PI 福田铜） 63UM',
                '生益二对半双面无胶电解SF202 2018DTN250A KNV（钟渊TPI 南亚铜）86UM',
                '生益半对半单面无胶压延 SF201 0518SRN250A SGF 30.5um',
                '生益一对一单面无胶压延SL 1035SRL250A SGB 60UM',
                '生益一对1/3双面无胶电解 SF202 1012DTN250A KQN 49UM',
                '生益二对半双面无胶压延SF202 2018DRN250A 钟渊TPI+福田铜）86UM',
                '生益二对二双面无胶压延 SF202 2070DRN250AKAN 190UM',
                '生益二对一单面无胶电解SL 2035SSL250A SNV 钟渊pi，南亚铜 85UM',
                '生益一对一无胶电解 SF202 1035DTN500A KKV 500宽幅（钟渊PI，铜是南亚）95UM',
                '生益一对1.5双面无胶电解SF202 1050DTN250A UDN 25PI 50铜 宇部加德福 125UM',
                '生益一对二双面无胶压延 SF202 1070DRN250AKAN 165UM',
                '招远春鹏一对一双面电解CODE252025HJR4（25UM铜）国产膜加上亨通铜 115UM',
                '三益一对一单面无胶压延 D2LS2535HA1 60UM'],
 'top_coverlay': ['正业半对半黄色覆盖膜 ZYC1215H7(国风PI）27.5UM',
                  '富邦半对半哑光黑色覆盖膜 FBB1215 27.5UM',
                  '富邦一对一白色覆盖膜 FBW2525 +15白油 65UM',
                  '富邦一对一黄色覆盖膜 FBH2525KD 50UM 单面板',
                  '富邦半对一黄色覆盖膜（25胶） FBH1225(天华PI) 37.5UM',
                  '富邦一对一黑色覆盖膜 FBB2525 50UM',
                  '富邦半对一黑色覆盖膜（25胶） FBB1225(天华PI) 37.5UM',
                  '台虹半对半黄色覆盖膜 FHT0520S2R3 达麦PI 33UM 大钢片专用',
                  '富邦半对半白色覆盖膜 FBW1215 +15白油 42.5UM',
                  '富邦一对一黄色覆盖膜 FBH2530HD 30UM胶 55UM',
                  '生益一对一黄色覆盖膜 SF305C 1025NA250A L 50UM',
                  '台虹一对一黄色覆盖膜 FHT1025 达麦PI 50UM',
                  '台虹半对一黄色覆盖膜 FHT0525S2 达麦PI 37.5UM',
                  '生益一对一黑色覆盖膜 SF315C 1025BT250A H 50UM',
                  '台虹半对半黄色覆盖膜 FHT0515 达麦PI 27.5UM',
                  '富邦半对一黑色覆盖膜（35胶） FBB1235(天华PI) 47.5UM',
                  '富邦一对一黑色覆盖膜（35胶） FBB2535 60UM',
                  '富邦一对一黄色覆盖膜 FBH2525HD 50UM',
                  '宏天一对二黄色覆盖HC2550JB1（50胶）PI达迈 75UM',
                  '宏天二对一黄色覆盖MHC2552XB1（25胶 50PI）PI达迈 75U',
                  '台虹一对一黄色覆盖膜 FHT1035 达麦PI 35UM胶 60UM',
                  '宏天一对一黄色覆盖HC2535JB1 菲码特PI 35胶 60UM 500宽幅',
                  '新高半对半黄色覆盖膜（15胶） ASC-FC015SIT1 钟渊PI 27.5UM',
                  '新高半对一黄色覆盖膜（25胶） ASC-FC025SIT1(钟渊PI) 37.5UM',
                  '新高半对半黄色覆盖膜（20胶） ASC-FC020SIT1 钟渊PIPI 33UM',
                  '新高一对一黄色覆盖膜（25胶）ASC-FC125SIT1 钟渊PIPI 50UM',
                  '新高一对一黄色覆盖膜（35胶）ASC-FC135SIT1 钟渊PIPI 60UM',
                  '恒驰半对半覆盖膜（15胶） HCF0515 27.5UM'],
 'bottom_coverlay': ['台虹半对半黄色覆盖膜 FHT0520S2R3 达麦PI 33UM 大钢片专用',
                     '富邦半对半哑光黑色覆盖膜 FBB1215 27.5UM',
                     '正业半对半黄色覆盖膜 ZYC1215H7(国风PI）27.5UM',
                     '富邦一对一白色覆盖膜 FBW2525 +15白油 65UM',
                     '富邦一对一黄色覆盖膜 FBH2525KD 50UM 单面板',
                     '富邦半对一黄色覆盖膜（25胶） FBH1225(天华PI) 37.5UM',
                     '富邦一对一黑色覆盖膜 FBB2525 50UM',
                     '富邦半对一黑色覆盖膜（25胶） FBB1225(天华PI) 37.5UM',
                     '富邦半对半白色覆盖膜 FBW1215 +15白油 42.5UM',
                     '富邦一对一黄色覆盖膜 FBH2530HD 30UM胶 55UM',
                     '生益一对一黄色覆盖膜 SF305C 1025NA250A L 50UM',
                     '台虹一对一黄色覆盖膜 FHT1025 达麦PI 50UM',
                     '台虹半对一黄色覆盖膜 FHT0525S2 达麦PI 37.5UM',
                     '生益一对一黑色覆盖膜 SF315C 1025BT250A H 50UM',
                     '台虹半对半黄色覆盖膜 FHT0515 达麦PI 27.5UM',
                     '富邦半对一黑色覆盖膜（35胶） FBB1235(天华PI) 47.5UM',
                     '富邦一对一黑色覆盖膜（35胶） FBB2535 60UM',
                     '富邦一对一黄色覆盖膜 FBH2525HD 50UM',
                     '宏天一对二黄色覆盖HC2550JB1（50胶）PI达迈 75UM',
                     '宏天二对一黄色覆盖MHC2552XB1（25胶 50PI）PI达迈 75U',
                     '台虹一对一黄色覆盖膜 FHT1035 达麦PI 35UM胶 60UM',
                     '宏天一对一黄色覆盖HC2535JB1 菲码特PI 35胶 60UM 500宽幅',
                     '新高半对半黄色覆盖膜（15胶） ASC-FC015SIT1 钟渊PI 27.5UM',
                     '新高半对一黄色覆盖膜（25胶） ASC-FC025SIT1(钟渊PI) 37.5UM',
                     '新高半对半黄色覆盖膜（20胶） ASC-FC020SIT1 钟渊PIPI 33UM',
                     '新高一对一黄色覆盖膜（25胶）ASC-FC125SIT1 钟渊PIPI 50UM',
                     '新高一对一黄色覆盖膜（35胶）ASC-FC135SIT1 钟渊PIPI 60UM',
                     '恒驰半对半覆盖膜（15胶） HCF0515 27.5UM'],
 'pi_stiffener': ['进口红色SKC-ZT-7025H 0.2MM',
                  '进口红色SKC-ZT-2025H 0.075MM',
                  '进口红色SKC-ZT-3025H 0.1MM',
                  '进口红色SKC-ZT-4025H 0.125MM',
                  '进口红色SKC-ZT-5025H 0.15MM',
                  '进口红色SKC-ZT-6025H 0.175MM',
                  '进口红色SKC-ZT-8025H 0.225MM',
                  '进口红色SKC-ZT-9025H 0.25MM',
                  '进口纯SKC 红色 SJR-9025S 0.25MM',
                  '进口纯SKC 红色 SJR-7025S 0.20MM',
                  '进口纯SKC 红色 SJR-8025S 0.225MM',
                  '进口纯SKC 红色 SJR-5025S 0.15MM',
                  '富邦无胶PI黑色 FB-8000S 0.2MM 黑色',
                  '富邦无胶PI黑色 FB-4000S 0.1MM',
                  '富邦无胶PI红色 SKC-FB-8000H 0.2MM',
                  '富邦无胶PI红色 FB-4000H 0.1MM',
                  '富邦无胶PI红色 SKC-FB-3000H 0.075MM',
                  '富邦无胶PI红色 SKC-FB-9000H 0.225MM',
                  '富邦无胶PI红色 FB-5000H 0.125MM',
                  '富邦无胶PI红色 FB-7000H 0.175MM',
                  '进口纯SKC 红色 SJR-3025S 0.10MM',
                  '早禾红色 SKC PI-10025E 0.275MM'],
 'pure_adhesive': ['联致 PP片 GL-3OBCF (NM)3313，80UM',
                   '热固纯胶 华硕 ADI-12P(W) 12UM',
                   '热固纯胶 华硕 ADI-25P(W) 25UM',
                   '热固导电纯胶 ICB-600 50UM',
                   '东洋 TSC250-40 40UM',
                   '热固纯胶 东溢 P40-250A1 (A) 40UM',
                   '热固纯胶 华硕 ADI-50P(W) 50UM',
                   '斗山 PP片 DFP DS-7402-BS DF80 1078R62 80UM',
                   '环氧热固纯胶 有沢AU-15KA 15um',
                   '环氧热固纯胶 有沢AU-25KA 25um',
                   '联致 PP片 GL-30BCF (NM) 1067 60UM',
                   '联致 PP片 GL-30BCF（NM）1080，80UM',
                   '联致 PP片 GL-3OBCF (NM)3313，100UM'],
 'emi_film': ['西陆 PC800L 18um',
              '东洋AS-002 18um',
              '东洋-200 18um',
              '鑫丰海 FH-3022',
              '宏庆 HCF-6500G-2',
              '西陆 PC800W 18um (PI带手柄专用）',
              '西陆 PC800 18um 透明离型膜260宽幅'],
 'steel_stiffener': ['镀镍钢片+导电纯胶', '镀镍', '钢片+纯胶', '钢片'],
 'fr4_stiffener': ['黄色无卤FR4+华硕纯胶40UM（PET)', '黄色无卤FR4+热固纯胶25UM', '黄色无卤FR4+TESA 4972', '黄色无卤FR4+TESA8853'],
 'double_sided_tape': ['3M 9495MP (3M200) 0.1mm',
                       '3M 9077 0.05mm 耐高温',
                       'TESA 8853 0.05mm 耐高温',
                       'TESA 8854 0.1mm耐高温',
                       'TESA 4972 0.05mm',
                       '3M 9495MP (3M200) 0.145mm',
                       '3M 9495LE (3M300) 0.175mm',
                       '3M 467 0.05mm',
                       '3M 9471LE 0.05mm',
                       'TESA 4982 0.1mm',
                       '3M 966 0.05mm 耐高温'],
 'high_temp_tape': ['黄色0.08mm', '黑色0.05mm', 'PI5030胶带厚度0.08高温胶耐260度高温', 'PI2525胶带贴合厚度0.05高温胶耐260度高温'],
 'blister_tray': ['黑色XN4号 尺寸:120*75 8格',
                  '黑色70号 尺寸125.5*25.5 16格',
                  '黑色165号 尺寸15*10 220格',
                  '黑色38号 尺寸18*39 56格',
                  '黑色XN2号 尺寸20*15 121格',
                  '黑色XN1号 尺寸53*43 20格',
                  '透明3号 尺寸32.5*67 20格',
                  '透明36号 尺寸12*62 48格',
                  '透明43号 尺寸22.5*97.5 22格',
                  '透明60号 尺寸18.5*154 16格'],
 'protective_film': ['100透明PET 保护膜GXW2AH1 中粘膜', '75#透明PET 保护膜GX77AH4 高粘膜', '75#透明PET 保护膜GX72AL 低粘膜'],
 'uv_adhesive': ['白色透明UV胶', '黑色UV胶', '黑色热固硬胶']}

# MI 表及辅料表下拉范围。
PARAM_DICTS = {'customer_levels': ['A类客户', 'B类客户', 'C类客户'],
 'stages': ['样  品', '量  产'],
 'batch_types': ['首批', '返单'],
 'board_types': ['通用基础', '双面板', '单面板', '双面阻抗', '多层板', '模组板', '电容屏', '电池板', '软硬结合', '大钢片电容屏'],
 'inks': ['感光黑油（哑色）（软板）HBT-8100(哑黑）',
          '感光緑油（软板）优立PSM-800FG4 （深绿）',
          '感光緑油（软板）优立PSM-800FG3（中绿）',
          '太阳感光橘红色黄油（软板） PSR9000FLX501OR',
          '感光橘黄色黄油（软板）优立PSM-800FY4',
          '优立感光浅緑色油墨（软板）优立PSM-800FG-Y 常用'],
 'immersion_gold': ['镍:80-120u" 金 1.5-3u"',
                    '镍:80-120u" 金 1.0-3u"',
                    '镍:80-100u" 金 1.0-3u"(磨板+喷砂）',
                    '镍:40-60u" 金1.0u"以上(磨板+喷砂）外发裕维',
                    '镍:60-100u" 金 1.2-3u"（模组手指）',
                    '镍:80-100u" 金 1.0-3u"（焊接手指）',
                    '镍:60-100u" 金 1.0-3u"(哑金）',
                    '镍:120-200u" 金 2.0-3u"',
                    '镍:80-120u" 金 2.0-3u"',
                    '镍:2-6UM 钯0.05UM以上 金 0.05UM以上',
                    '镍:60-100u" 金 2-3u"（模组手指）',
                    '镍:60-100u" 金 1.5-3u"（模组手指）'],
 'aux_third_ops': ['激光', '钻孔', '切割', '冲切', '锣板'],
 'aux_files': ['CT.DXF',
               'CB.DXF',
               'CT-H 钢模',
               'CB-H 钢模',
               'FR4-H 钢模',
               'FR4-1-H 钢模',
               'FR4-2-H 钢模',
               'PI-H 钢模',
               'PI-S 刀模',
               'PI-1-S 刀模',
               'PI-2-S 刀模',
               'PI-1-H 钢模',
               'PI-2-H 钢模',
               'FR4.DXF',
               'FR4-1.DXF',
               'FR4-2.DXF',
               'PI.DXF',
               'PI-1.DXF',
               'PI-2.DXF',
               'YM',
               'YM-1',
               'YM-2',
               'YM-3',
               'YM-4',
               'AD',
               'AD-1',
               'AD-2',
               'AD-3',
               'A',
               'A-1',
               'A-2',
               'A-3',
               'GWJ',
               'GWJ-1',
               'GWJ-2',
               'CT.DRL',
               'CB.DRL',
               'FR4.DRL',
               'PI.DRL',
               'FR4-1.DRL',
               'FR4-2.DRL',
               'PI-1.DRL',
               'PI-2.DRL'],
 'aux_orientations': ['膜面朝上',
                      '膜面朝下',
                      '易撕面向上',
                      '易撕面向下',
                      'FR4面向上',
                      'FR4面向下',
                      'PI面向下',
                      'PI面向上',
                      '白色面向下',
                      '铜泊面向下',
                      '铜泊面向上'],
 'steel_spec_types': ['卷料', '单PCS', '条贴'],
 'steel_thicknesses': ['0.1MM', '0.15MM', '0.2MM', '0.25MM', '0.3MM'],
 'fr4_thicknesses': ['0.1+0.025MM',
                     '0.15+0.025MM',
                     '0.2+0.025MM',
                     '0.25+0.025MM',
                     '0.3+0.025MM',
                     '0.1+0.05MM',
                     '0.15+0.05MM',
                     '0.20+0.05MM',
                     '0.25+0.05MM',
                     '0.3+0.05MM',
                     '0.1+0.1MM',
                     '0.15+0.1MM',
                     '0.20+0.1MM',
                     '0.25+0.1MM',
                     '0.3+0.1MM']}

OFFICIAL_MATERIALS = [
    normalize_record("official_materials", {
        "id": f"mat-{key}-{index}", "material_type_key": key, "name": name,
        "sort_order": index,
        **({"default_spec": "卷料", "default_thickness": "0.1MM"}
           if key == "steel_stiffener" else {}),
        **({"default_thickness": "0.20+0.05MM"} if key == "fr4_stiffener" else {}),
    })
    for key, names in _MATERIAL_NAMES.items()
    for index, name in enumerate(names, 1)
]
PARAM_DICT_CATEGORIES = [
    {"key": key, "label": label, "keywords": keywords, "is_builtin": True, "sort_order": order}
    for key, label, keywords, order in (
        ("inks", "油墨型号", ["油墨", "丝印", "绿油", "黑油", "阻焊"], 10),
        ("immersion_gold", "沉镍金规格", ["沉镍金", "沉金", "化金"], 20),
        ("aux_third_ops", "辅料加工方式", [], 30),
        ("aux_files", "辅料文件 / 模具", [], 40),
        ("aux_orientations", "辅料加工朝向", [], 50),
        ("board_types", "产品板类选项", [], 60),
        ("customer_levels", "客户级别选项", [], 70),
        ("steel_spec_types", "钢片来料规格", ["钢片"], 80),
        ("steel_thicknesses", "钢片厚度规格", ["钢片"], 90),
        ("fr4_thicknesses", "FR4厚度规格", ["FR4"], 100),
    )
]


def legacy_param_categories(items):
    categories = list(PARAM_DICT_CATEGORIES)
    known = {row["key"] for row in categories} | {"stages", "batch_types"}
    labels = {row["label"].casefold() for row in categories}
    for item in items:
        key = item["dict_key"]
        if key in known:
            continue
        label = key
        suffix = 2
        while label.casefold() in labels:
            label = f"{key}（{suffix}）"
            suffix += 1
        categories.append(normalize_record("param_dict_categories", {
            "key": key, "label": label, "sort_order": (len(categories) + 1) * 10,
        }))
        known.add(key)
        labels.add(label.casefold())
    return categories


PARAM_DICT_ITEMS = [
    normalize_record("param_dict_items", {
        "id": f"param-{key}-{index}", "dict_key": key, "value": value, "sort_order": index,
    })
    for key, values in PARAM_DICTS.items()
    for index, value in enumerate(values, 1)
]


def _step(anchor, name, description="", *, file="", extra="", remark="", model=False, sub=()):
    return {
        "anchor_key": anchor, "name": name, "description": description, "file_suffix": file,
        "extra_param": extra, "remark": remark, "model_placeholder": model, "sub_rows": list(sub),
    }


_INSPECTION = "依据工艺要求，实测数据:"
_MODULES = [
    ("cut", "开料", "基材与线路", [_step("cut", "开料")]),
    ("bake", "基材烘烤", "基材与线路", [
        _step("bake", "烘烤", "150 度 2H（电池板和有胶材料要烘烤）"),
    ]),
    ("drill", "钻孔", "基材与线路", [
        _step("drill", "钻孔", "最小孔径", file="F01.DRL", extra="0.15MM", model=True,
              sub=({"description": "有槽孔"},)),
    ]),
    ("vcp", "黑孔+VCP", "基材与线路", [
        _step("vcp", "黑孔+VCP", "孔铜厚度保证", extra="8-12UM",
              remark="有胶材料或者是无胶材料PI厚度大于等于50UM的要备注过两次黑孔"),
        _step("vcp_check", "检查", _INSPECTION),
    ]),
    ("microetch", "微蚀", "基材与线路", [_step("microetch", "微蚀")]),
    ("dry_film", "干膜+曝光", "基材与线路", [
        _step("dry_film", "干膜+曝光", "使用膜下黑片", file="GTL / GBL", model=True),
        _step("develop", "显影"),
        _step("develop_check", "显影检"),
    ]),
    ("etch", "蚀刻+去膜", "基材与线路", [
        _step("etch", "蚀刻+去膜", "最小线宽:0.000±0.02 最小线距:0.000±0.02\n"
              "补偿后：最小线宽:0.00 最小线距：0.00\n"
              "细手指：\n菲林线宽:0.00MM\n蚀刻线宽:0.00±0.02MM"),
        _step("line_check", "线检"),
        _step("post_etch_microetch", "微蚀"),
        _step("aoi", "AOI", remark="线圈板有盲区的产品要做AOI"),
    ]),
    ("coverlay", "贴覆盖膜套装", "补强与辅料", [
        _step("coverlay", "贴覆盖膜", "对C线及孔贴覆盖膜"),
        _step("coverlay_cold_press", "冷压"),
        _step("coverlay_press", "压合", "FPC总厚：0.1+/-0.03MM", remark="25UM以上胶阻胶膜压合"),
        _step("coverlay_bake", "烘烤", "160 度 1H"),
        _step("coverlay_check", "检查", _INSPECTION),
    ]),
    ("chemical_clean", "化学清洗", "线路与表面处理", [_step("chemical_clean", "化学清洗")]),
    ("ink_top", "正面印油墨", "线路与表面处理", [
        _step("silkscreen_ink_top", "印油墨", "正面丝印", file="GTSO", model=True,
              sub=({"description": "感光黑油（哑色）（软板）HBT-8100(哑黑）"},)),
        _step("ink_prebake", "预烤"),
        _step("ink_exposure", "曝光+显影", "使用曝光菲林", file="GTS", extra="油墨厚度:15+/-5UM",
              model=True),
    ]),
    ("ink_bottom", "反面印油墨", "线路与表面处理", [
        _step("silkscreen_ink_bottom", "印油墨", "反面丝印弯折绿油", file="LY2",
              extra="油墨厚度:15+/-5UM", model=True,
              sub=({"description": "冠品热固緑色油（软板） L45LG20 （模组弯折专用） "
                    "永助热固緑色油（软板） YZ-600 GH9(D17)（模组弯折专用）"},)),
        _step("ink_bake", "烘烤", "分段烘烤：\n第一阶段：90度 10分钟\n第二阶段：120度 10分钟\n"
              "第三阶段：160度 60分钟，黄油第三段40分钟"),
    ]),
    ("enig", "沉镍金", "线路与表面处理", [
        _step("enig", "沉镍金", '镍:80-120u" 金 1.0-3u"'),
        _step("gold_protect", "金面保护剂"),
        _step("salt_spray", "盐雾测试"),
        _step("enig_check", "检查", _INSPECTION),
    ]),
    ("target_punch", "靶冲", "成型与测试", [
        _step("target_punch", "靶冲", "贴电磁膜的产品丝印需放在电磁膜后面\n"
              "PI上有丝印线的产品丝印需放在PI后面"),
    ]),
    ("etest", "电测", "成型与测试", [
        _step("etest", "电测", "飞针测试", file="TEST", model=True),
    ]),
    ("pi_stiffener", "贴PI补强套装", "补强与辅料", [
        _step("pi_stiffener", "贴PI补强", "沿正面S线贴合PI补强"),
        _step("pi_press", "压合", "FPC+PI补强=0.3+0.03/-0.03MM"),
        _step("pi_bake", "烘烤", "160 度 1H"),
        _step("pi_check", "检查", _INSPECTION),
    ]),
    ("clean_028", "清洁", "成型与测试", [_step("clean_028", "清洁", "针对028客户")]),
    ("emi_film", "贴电磁膜套装", "补强与辅料", [
        _step("emi_film", "贴正反电磁膜", "沿YM线贴合正反面电磁膜"),
        _step("emi_press", "压合", "撕膜"),
    ]),
    ("plasma", "等离子清洗", "线路与表面处理", [_step("plasma", "等离子清洗")]),
    ("legend", "印字符套装", "线路与表面处理", [
        _step("legend", "印字符", "正面白色字符", file="GTO", model=True,
              sub=({"description": "反面白色字符", "file_suffix": "GBO", "model_placeholder": True},)),
        _step("legend_bake", "烘烤", "160 度 1H"),
    ]),
    ("laser", "激光外形+清洁", "成型与测试", [
        _step("laser", "激光外形", "激光：", file="GKO", model=True),
        _step("laser_clean", "清洁", "清洁激光碳化物"),
    ]),
    ("steel_stiffener", "贴钢片补强套装", "补强与辅料", [
        _step("steel_stiffener", "贴钢片补强", "参照图纸，对准外形正面贴",
              extra="FPC+钢片总厚："),
        _step("steel_press", "压合", "钢片接地阻值少于10欧姆"),
        _step("steel_bake", "烘烤", "160 度 1H"),
        _step("steel_check", "检查", _INSPECTION),
    ]),
    ("smt", "SMT套装", "成型与测试", [
        _step("smt", "SMT", "本厂", extra="连片贴件"),
        _step("smt_stencil", "SMT", file="钢网", model=True),
        _step("iqc", "IQC"),
    ]),
    ("double_sided_tape", "贴双面胶", "补强与辅料", [
        _step("double_sided_tape", "贴双面胶", "参照图纸，对准外形反面贴(带手撕位)"),
    ]),
    ("conductive_tape", "贴导电双面胶", "补强与辅料", [
        _step("conductive_tape", "贴导电双面胶", "参照图纸，对准外形钢片表面贴(带手撕位)"),
    ]),
    ("high_temp_tape", "贴高温胶", "补强与辅料", [
        _step("high_temp_tape", "贴高温胶", "参照图纸，将高温胶贴在元件区域"),
    ]),
    ("fqc", "FQC", "检验与交付", [_step("fqc", "FQC")]),
    ("fqa", "FQA", "检验与交付", [_step("fqa", "FQA")]),
    ("pack", "包装入库", "检验与交付", [
        _step("pack", "包装入库", "连片出货+真空", remark=PACK_LABEL_REMARK),
    ]),
]
OFFICIAL_MODULES = [
    normalize_record("official_modules", {
        "id": f"mod_{key}", "name": name, "category": category,
        "anchor_key": steps[0]["anchor_key"], "steps": steps, "sort_order": order * 10,
    })
    for order, (key, name, category, steps) in enumerate(_MODULES, 1)
]

_TAPE_BINDING_ANCHORS = {
    "anchor_occurrence": "last",
    "fallback_anchors": [
        {"anchor_key": anchor, "insert_position": "before", "anchor_occurrence": "last"}
        for anchor in ("fqa", "pack")
    ],
}
MATERIAL_BINDINGS = [
    normalize_record("material_bindings", {
        "id": f"bind-{key}", "material_type_key": key, "module_id": f"mod_{module}",
        "insert_position": position, "anchor_key": anchor, "sort_order": order * 10,
        **(_TAPE_BINDING_ANCHORS if key in ("double_sided_tape", "high_temp_tape") else {}),
    })
    for order, (key, module, position, anchor) in enumerate((
        ("top_coverlay", "coverlay", "before", "chemical_clean"),
        ("bottom_coverlay", "coverlay", "before", "chemical_clean"),
        ("pi_stiffener", "pi_stiffener", "after", "etest"),
        ("emi_film", "emi_film", "before", "legend"),
        ("steel_stiffener", "steel_stiffener", "after", "laser_clean"),
        ("double_sided_tape", "double_sided_tape", "before", "fqc"),
        ("high_temp_tape", "high_temp_tape", "before", "fqc"),
    ), 1)
]

_BASE_MODULES = (
    "cut", "bake", "drill", "vcp", "microetch", "dry_film", "etch", "chemical_clean",
    "ink_top", "ink_bottom", "enig", "target_punch", "etest", "legend", "laser", "fqc",
    "fqa", "pack",
)
BOARD_FRAMEWORKS = [
    normalize_record("board_frameworks", {
        "board_type": board, "display_name": f"{board}框架", "is_default": board == "通用基础",
        "module_ids": [f"mod_{key}" for key in _BASE_MODULES
                       if board != "单面板" or key != "vcp"],
    })
    for board in ("通用基础", "双面板", "单面板", "多层板", "电池板")
]

CUSTOMER_RULES = [
    normalize_record("customer_rules", {
        "id": f"customer-{code}", "customer_code": code, "customer_label": f"{code}客户",
        "rules": [{"uid": f"rule-{code}", **action}],
    })
    for code, action in (
        ("206", {"action": "append_note", "anchor_key": "enig", "text_payload": "206客户发鼎盛"}),
        ("028", {"action": "insert_module", "anchor_key": "pi_stiffener", "module_id": "mod_clean_028"}),
        ("213", {"action": "append_note", "anchor_key": "fqa", "text_payload": "213客户连片出货的要涨缩"}),
    )
]

OFFICIAL_LIBRARY = {
    "param_dict_categories": PARAM_DICT_CATEGORIES,
    "material_types": MATERIAL_TYPES,
    "official_materials": OFFICIAL_MATERIALS,
    "param_dict_items": PARAM_DICT_ITEMS,
    "official_modules": OFFICIAL_MODULES,
    "material_bindings": MATERIAL_BINDINGS,
    "board_frameworks": BOARD_FRAMEWORKS,
    "customer_rules": CUSTOMER_RULES,
}


GENERIC_EMPTY_LIBRARY = {
    **{catalog: [] for catalog in OFFICIAL_CATALOGS},
    "board_frameworks": [{
        "board_type": "默认流程", "display_name": "默认流程", "is_default": True, "module_ids": [],
    }],
}


def _template_column(key, label, col, role="custom", input_type="text"):
    return {"key": key, "label": label, "col": col, "role": role, "input_type": input_type, "dict_key": ""}


def default_generic_template_schema() -> TemplateSchema:
    return {
        "version": 1,
        "name": "通用空白示例模板",
        "source_file_name": "",
        "header_fields": [
            {"key": key, "label": label, "sheet": "MI", "cell": cell,
             "role": key, "input_type": "text", "dict_key": ""}
            for key, label, cell in (
                ("model_no", "产品型号", "C3"),
                ("customer_code", "客户编码", "F3"),
                ("board_type", "产品类型", "C4"),
            )
        ],
        "bom_table": {
            "enabled": True, "sheet": "MI", "start_row": 8, "template_rows": 4,
            "columns": [
                _template_column("seq_no", "序号", 1, "seq_no", "auto_seq"),
                _template_column("material_name", "物料名称", 2, "material_name"),
                _template_column("spec_type", "规格型号", 3),
                _template_column("remark", "备注", 4),
            ],
        },
        "flow_table": {
            "enabled": True, "sheet": "MI", "start_row": 15, "template_rows": 6,
            "columns": [
                _template_column("seq_no", "序号", 1, "seq_no", "auto_seq"),
                _template_column("step_name", "工序名称", 2, "step_name"),
                _template_column("work_desc", "作业说明", 3, input_type="multiline"),
                _template_column("remark", "备注", 4),
            ],
        },
    }
