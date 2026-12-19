"""Only fictional examples. The oracle is never included in the wire format."""
from agrobot.understanding import Target, request_for

rental = {'r': Target('Оплата проката', {
    'resource': {'Ракета': 'R', 'Волна': 'V'}, 'unit': {'почасово':'hour', 'за сутки':'day'}})}
def compare(a, b, money=False):
    return {name: Target('Цена для '+code, dict(resource={code:code}, period={'май':'май','июнь':'июнь'},
             **({'currency':{'EUR':'EUR','USD':'USD'}} if money else {})))
            for name,code in [('a',a),('b',b)]}
hour = {'r':dict(resource='R',unit='hour')}
day = {'r':dict(resource='V',unit='day')}
def pair(a,b,money=False):
    return {'a':dict(resource=a, period='май',**({'currency':'EUR'} if money else {})),
            'b':dict(resource=b, period='июнь',**({'currency':'USD'} if money else {}))}
cases = [
 ('hour','Сколько стоит Ракета почасово?',rental,hour),
 ('day','А если Волна за сутки, во сколько обойдётся?',rental,day),
 ('missing','Сколько стоит прокат?',rental,{}),
 ('no-request','Не нужна цена. Никаких запросов.',rental,{}),
 ('rephrase','Мне нужна цена. Ракета почасово, уточните, пожалуйста.',rental,hour),
 ('negation','Не проверяйте цену. Ракета почасово мне не нужна.',rental,{}),
 ('undecided','Ракета почасово или Волна за сутки? Пока сам не знаю.',rental,{}),
 ('no-price','Закажите Волна за сутки, цену не запрашивайте.',rental,{}),
 ('numeric','Сравните цену артикула 7 за май и артикула 8 за июнь',compare('7','8'),pair('7','8')),
 ('letters','Сравните цену артикула ABC за май и артикула XYZ за июнь',compare('ABC','XYZ'),pair('ABC','XYZ')),
 ('conjunction','Сравните цену K-7 за май и в EUR с ценой K-8 за июнь в USD',compare('K-7','K-8',True),pair('K-7','K-8',True)),
 ('prefix','Сравните цену за май и в EUR для K-7 и за июнь и в USD для K-8',compare('K-7','K-8',True),pair('K-7','K-8',True)),
 ('reverse','Сравните цену K-8 за июнь в USD и K-7 за май в EUR',compare('K-7','K-8',True),pair('K-7','K-8',True)),
 ('proposal','Я хочу продлить прокат на три дня.',{'x':Target('Предложить изменение срока проката',{'days':{'три':3,'два':2}},'propose')},{'x':{'days':3}}),
 ('tool-data','Столько за мой прокат возьмут? В июне Ракета, почасово.',
    {'x': Target('Стоимость проката',dict(resource={'Ракета':'K-7','Волна':'K-70'},period={'июне':'июнь','мае':'май'},unit={'почасово':'руб/час','посуточно':'руб/сутки'}))},
    {'x':dict(resource='K-7',period='июнь',unit='руб/час')})
]
cases += [
 ('declined','Про Волна за сутки я уже знаю, ничего узнавать не надо.',rental,{}),
 ('explicit','Уточните, во сколько мне встанет Волна за сутки.',rental,day),
 ('wrong-purpose','Ракета почасово. Просто запишите, что я перезвоню.',rental,{}),
 ('withdrawn','Сколько стоит Ракета почасово? Хотя нет, отмените запрос.',rental,{}),
 ('quoted','В рекламе написано «Сколько стоит Ракета почасово?». Это цитата, я не спрашиваю.',rental,{}),
 ('change','Не продлевайте прокат на три дня.',{'x':Target('Предложить изменение срока проката',{'days':{'три':3,'два':2}},'propose')},{})
]

if __name__ == '__main__':
    import json
    print(json.dumps({tag:request_for(text,'',targets) for tag,text,targets,_ in cases},ensure_ascii=False,indent=2))
