import datetime
import pandas as pd
import pandas.api.types
import numbers

def get_or_insert(dct,key,defaultVal):
    val = dct.get(key)
    if val==None:
        val = eval(defaultVal)
        dct[key] = val
    
    return val


def get_query_params(query_param_lists):
    query_params = {}
    for query_param in query_param_lists:
        if pd.isnull(query_param[1]) or str(query_param[1])=='':
            continue
        filter_list = get_or_insert(query_params, query_param[0], '[]')
        query_param = [ x for x in query_param if not pd.isnull(x) and x!='']
        filter_list.append(query_param[1] if len(query_param) < 3 or pd.isnull(query_param[2]) else tuple(query_param[1:]))
    
    return query_params


def create_smart_filter_mask(df,filter_str):
    return eval(filter_str)
    if filter_str.find('iloc') != -1 or filter_str.find('lambda') != -1:
        # This is a detailed Python formula, just replace the dataframe name
        return filter_str
        
    if filter_str.find("data") != -1:
        filter_str = filter_str.replace('data.[','data[').replace('data','data_df').replace('[',"['").replace(']',"']")
    filter_str = filter_str.replace('today','datetime.date.today()')

    if filter_str.find('==') != -1:
        filter_str = filter_str.replace("'","")

    filter_str = filter_str.replace("'\"","'").replace("\"'","'").replace("[''","['").replace("'']","']")
        
    return eval(filter_str)


def filter_query_params(query_params,data_df):
    if not query_params:
        return data_df

    for parameter,filter_list in query_params.items():
        for value in filter_list:
            if value is None:
                continue

            if parameter == 'Mask':
                smart_filter = create_smart_filter_mask(data_df, value)
                data_df = data_df[smart_filter]
                continue
            elif parameter == 'Query':
                data_df = data_df.query(value)
                continue
            operation = '=='
            if type(value) is tuple:
                value,operation = value
            
            if operation.strip() == '':
                operation = '=='
                
            if parameter is not None and  parameter not in data_df:
                raise Exception('Query Parameter %s is not applicable to set of datablocks' % parameter)
            if parameter in list(data_df):
                values = value.split('|') if isinstance(value,str) else []
                if len(values) > 1:
                    values = [ x.lower() for x in values ]
                    mask = data_df[parameter].str.lower().isin(values)
                    if operation is not None and operation.lower() == 'not':
                        mask = ~mask
                    data_df = data_df[mask]
                elif isinstance(value,str) and value.find('%') != -1:
                    mask = data_df[parameter].str.match("%s$" % value.replace("%",".*"),case=False).fillna(False)
                    if operation.lower() == 'not' or operation == '!=':
                        mask = ~mask
                    data_df = data_df[mask]
                elif isinstance(value,str) and operation == '==':
                    if not data_df.empty:
                        mask = data_df[parameter].str.lower() == value.lower()
                        data_df = data_df[mask]
                else:
                    if operation.lower() == 'not':
                        operation = '!='
                    if str(data_df[parameter].dtype) == 'object' and isinstance(value,numbers.Number):
                        value = str(int(value)) if value == int(value) else str(value)
                    elif pandas.api.types.is_numeric_dtype(data_df[parameter]) and isinstance(value,str):
                        try:
                            value = float(value)
                        except:
                            pass
                    data_df = data_df[~data_df[parameter].isnull()]
                    data_df = data_df.query('%s %s @value' % (parameter,operation))

    return data_df
