def comma_separated_values(s):
    if not s.any():
        return None
    try:
        return ', '.join(sorted(set([item.strip() for sublist in [ x for x in s.str.split(',') ] for item in sublist  if not pd.isnull(item)])))
    except:
        return None


def total_return(s):
    if not s.any():
        return None
    try:
        return (s.fillna(0)+1).prod() - 1 if s.isnull().any() else \
               (s+1).prod()-1
    except:
        return None
