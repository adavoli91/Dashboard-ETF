import numpy as np
import pandas as pd
import plotly.graph_objects as go
import yahooquery as yq
import streamlit as st
import base64
import io
from plotly.subplots import make_subplots
from matplotlib import colors

def get_rgba(colore: str, trasparenza: float = 0) -> str:
    '''
    Funzione per convertire il nome di un colore in RGBA.

    Args:
        colore: Nome del colore.
        trasparenza: Opacità: 0 corrisponde a nessuna trasparenza, 1 a totalmente trasparente.

    Returns:
        rgba: Stringa contenente il codice RGBA del colore.
    '''
    rgba = f'rgba{colors.to_rgba(colore, 1 - trasparenza)}'
    return rgba

class DashboardPAC:
    def __init__(self) -> None:
        '''
        Classe per implementare la dashboard relativa ad un PAC.

        Args: None.

        Returns: None.
        '''
        pass

    def prezzo_medio_carico(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Funzione per calcolare il prezzo medio di carico.

        Args:
            df: Dataframe che contiene le colonne 'Prezzo' e 'Quote'.

        Returns:
            df: Dataframe con la colonna aggiuntiva 'Prezzo medio di carico'.
        """
        df = df.copy()
        quote_tot, pmc, lista_pmc = 0, float('nan'), []
        for prezzo, quote in zip(df['Prezzo'], df['Quote']):
            # solo gli acquisti modificano il prezzo medio di carico
            if quote > 0:
                pmc = (pmc*quote_tot + prezzo*quote)/(quote_tot + quote) if quote_tot > 0 else prezzo
            quote_tot += quote
            lista_pmc.append(pmc)
        df['Prezzo medio di carico'] = lista_pmc
        #
        return df

    def nascondi_dopo_chiusura(self, serie: pd.Series, quote_cum: pd.Series) -> pd.Series:
        '''
        Funzione per nascondere i valori di uno strumento dopo la data in cui la posizione è stata chiusa.

        Args:
            serie: Serie da mascherare.
            quote_cum: Serie delle quote cumulate dello strumento, con lo stesso indice di 'serie'.

        Returns:
            serie: Serie con NaN dopo la data di chiusura della posizione.
        '''
        # chiuso = quote a 0 anche nella data precedente, dopo almeno un acquisto
        chiuso = (quote_cum == 0) & (quote_cum.shift(1) == 0) & (quote_cum.cummax() > 0)
        return serie.mask(chiuso)

    def leggi_dati_legenda(self) -> None:
        '''
        Funzione per leggere il dataframe che contiene la legenda degli ETF.

        Args: None.

        Returns: None.
        '''
        self.df_leg = pd.read_excel(self.file, sheet_name = 'Legenda')

    def leggi_dati_versamenti(self) -> None:
        '''
        Funzione per leggere il dataframe che contiene i versamenti.

        Args: None.

        Returns: None.
        '''
        df_vers = pd.read_excel(self.file, sheet_name = 'Versamenti')
        # controvalore
        df_vers['Controvalore'] = df_vers['Prezzo']*df_vers['Quote']
        # calcolo prezzo medio di carico
        df_vers = df_vers.groupby('ETF').apply(self.prezzo_medio_carico, include_groups = False).droplevel(1, axis = 0).reset_index().set_index('Data').sort_index()
        # calcolo quote cumulate
        df_temp = df_vers.groupby('ETF').apply(lambda group: group['Quote'].cumsum(), include_groups = False).reset_index().rename(columns = {'Quote': 'Quote cumulate'})
        df_vers = df_vers.merge(df_temp, on = ['Data', 'ETF'], how = 'left').set_index('Data')
        # controvalore cumulato
        df_vers['Controvalore cumulato'] = df_vers['Prezzo medio di carico']*df_vers['Quote cumulate']
        #
        self.df_vers = df_vers

    def pivot_versamenti(self) -> None:
        '''
        Funzione per fare il pivot del dataframe dei versamenti.

        Args: None.

        Returns: None.
        '''
        df_vers = self.df_vers.copy()
        # pivot per ETF
        df_vers_piv = df_vers.reset_index().pivot(index = 'Data', columns = 'ETF', values = [col for col in df_vers.columns if col not in ['Data', 'ETF']])
        #
        df_vers_piv['Quote'] = df_vers_piv['Quote'].fillna(0).astype(int)
        df_vers_piv['Controvalore'] = df_vers_piv['Controvalore'].ffill().fillna(0)
        df_vers_piv['Prezzo medio di carico'] = df_vers_piv['Prezzo medio di carico'].ffill()
        df_vers_piv['Quote cumulate'] = df_vers_piv['Quote cumulate'].ffill().fillna(0).astype(int)
        df_vers_piv['Controvalore cumulato'] = df_vers_piv['Controvalore cumulato'].ffill().fillna(0)
        #
        self.df_vers_piv = df_vers_piv
        self.list_etf = df_vers_piv.columns.levels[1]

    def ottieni_dati_storici(self) -> None:
        '''
        Funzione per ottenere i dati storici degli ETF.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_vers_piv = self.df_vers_piv.copy()
        # dati storici
        df_hist = []
        for ticker in df_leg['Ticker']:
            tick = yq.Ticker(ticker)
            df_temp = tick.history(period = 'max').reset_index()
            df_temp['date'] = pd.to_datetime(df_temp['date'].astype(str).str.split(' ').str[0])
            df_temp = df_temp.set_index('date')['adjclose'].loc[df_vers_piv.index.min():]
            df_temp = pd.DataFrame(df_temp).rename(columns = {'adjclose': df_leg.loc[df_leg['Ticker'] == ticker, 'ISIN'].values[0]})
            df_hist.append(df_temp)
        df_hist = pd.concat(df_hist, axis = 1)
        df_hist.columns = pd.MultiIndex.from_product((['Prezzo'], df_hist.columns))
        #
        self.df_hist = df_hist

    def calcola_rendimenti(self) -> None:
        '''
        Funzione per fare il pivot del dataframe dei rendimenti.

        Args: None.

        Returns: None.
        '''
        df_vers_piv = self.df_vers_piv.copy()
        df_hist = self.df_hist.copy()
        #
        df_rend = df_vers_piv[['Controvalore cumulato', 'Prezzo medio di carico']].copy()
        for ticker in df_rend.columns.levels[1]:
            df_rend['Peso', ticker] = df_rend['Controvalore cumulato', ticker]/df_rend['Controvalore cumulato'].sum(axis = 1)
        df_rend = df_rend.drop('Controvalore cumulato', axis = 1)
        # aggiungi prezzi storici
        df_rend = pd.concat((df_hist, df_rend), axis = 1).sort_index()                       # <- sort_index
        #
        df_rend['Prezzo'] = df_rend['Prezzo'].ffill()                                         # <- nuovo: prezzo mancante = ultimo disponibile
        df_rend['Peso'] = df_rend['Peso'].ffill()
        df_rend['Prezzo medio di carico'] = df_rend['Prezzo medio di carico'].ffill()
        # calcola rendimento
        for ticker in df_rend.columns.levels[1]:
            df_rend['Rendimento', ticker] = (df_rend['Prezzo', ticker] - df_rend['Prezzo medio di carico', ticker])/df_rend['Prezzo medio di carico', ticker]*100
        df_rend['Rendimento', 'Totale'] = (df_rend['Rendimento']*df_rend['Peso']).sum(axis = 1, min_count = 1)   # <- min_count
        # quote possedute e valore di mercato giornalieri                                     # <- nuovo
        df_quote = df_vers_piv['Quote cumulate'].reindex(df_rend.index).ffill().fillna(0)
        for ticker in df_quote.columns:
            df_rend['Quote cumulate', ticker] = df_quote[ticker]
            df_rend['Valore', ticker] = df_rend['Prezzo', ticker]*df_quote[ticker]
        #
        self.df_rend = df_rend

    def calcola_dd_portafoglio(self) -> None:
        '''
        Funzione per calolare il DD del portafoglio nel corso del tempo.

        Args: None.

        Returns: None.
        '''
        df_prezzi = self.df_rend['Prezzo']
        df_quote = self.df_rend['Quote cumulate']
        # rendimento rispetto al giorno precedente, con le quote del giorno precedente
        valore_attuale = (df_prezzi*df_quote.shift(1)).sum(axis = 1)
        valore_prec = (df_prezzi.shift(1)*df_quote.shift(1)).sum(axis = 1)
        # rendimento giornaliero
        rend = (valore_attuale - valore_prec)/valore_prec
        # rendimento cumulato
        rend = (1 + rend).cumprod()
        self.rend = rend
        # DD
        self.dd = ((rend - rend.cummax())/rend.cummax())

    def tick_plot(self) -> None:
        '''
        Funzione per fare ottenere i tick per i grafici.

        Args: None.

        Returns: None.
        '''
        df_vers_piv = self.df_vers_piv.copy()
        #
        dict_mesi = {1: 'Gen', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'Mag', 6: 'Giu', 7: 'Lug', 8: 'Ago', 9: 'Set', 10: 'Ott', 11: 'Nov', 12: 'Dic'}
        ticks = pd.date_range(df_vers_piv.index.min(), df_vers_piv.index.max(), freq = '3ME')
        ticktext = [f"{dict_mesi[d.month]} {d.year}" for d in ticks]
        #
        self.ticks = ticks
        self.ticktext = ticktext

    def calcola_tir(self, flussi: pd.Series) -> float:
        '''
        Funzione per calcolare il tasso interno di rendimento (TIR) annuo di una serie di flussi di cassa.

        Args:
            flussi: Serie dei flussi di cassa (negativi gli esborsi, positivi gli incassi), con le date come indice.

        Returns:
            tir: TIR annuo.
        '''
        anni = ((flussi.index - flussi.index[0]).days/365.25).to_numpy()
        van = lambda r: (flussi.to_numpy()/(1 + r)**anni).sum()
        # bisezione: il VAN decresce al crescere del tasso
        r_min, r_max = -0.99, 10
        for _ in range(200):
            tir = (r_min + r_max)/2
            if van(tir) > 0:
                r_min = tir
            else:
                r_max = tir
        return tir

    def tabella_sintesi(self) -> None:
        '''
        Funzione per mostrare la tabella di sintesi del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_vers = self.df_vers.copy()
        df_vers_piv = self.df_vers_piv.copy()
        df_rend = self.df_rend.copy()
        dd = self.dd.copy()
        # valori all'ultima data
        controvalore = df_rend['Valore'].iloc[-1].sum()
        capitale = df_vers_piv['Controvalore cumulato'].iloc[-1].sum()
        guadagno = controvalore - capitale
        guadagno_perc = guadagno/capitale*100
        # flussi di cassa: acquisti negativi, vendite positive, controvalore finale positivo
        flussi = -df_vers['Controvalore'].groupby(level = 0).sum()
        flussi = pd.concat((flussi, pd.Series({df_rend.index[-1]: controvalore}))).groupby(level = 0).sum()
        tir = self.calcola_tir(flussi)*100
        # giorni dall'ultimo picco
        t_ultimo_picco = int((dd.index[-1] - dd[dd >= 0].index[-1]).days)
        #
        df_sintesi = pd.DataFrame({'Indicatore': ['Controvalore', 'Capitale investito', 'Guadagno', 'Guadagno (%)', 'TIR', 'DD attuale', 'DD massimo', 'Anni trascorsi'],
                                   'Valore': [f'{controvalore:,.2f} €'.replace(',', ' '), f'{capitale:,.2f} €'.replace(',', ' '), f'{guadagno:,.2f} €'.replace(',', ' '),
                                              f'{guadagno_perc:.1f}%', f'{tir:.1f}%', f'{dd.iloc[-1]*100:.1f}% ({t_ultimo_picco} giorni)', f'{dd.min()*100:.1f}%',
                                              f'{(df_rend.index[-1] - df_rend.index[0]).days/365.25:.1f}']})
        st.dataframe(df_sintesi, hide_index = True)

    def grafico_rendimenti(self) -> None:
        '''
        Funzione per fare il grafico dei rendimenti.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_rend = self.df_rend.copy()
        dd = self.dd
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        # quote cumulate per ogni giorno
        quote_cum = self.df_vers_piv['Quote cumulate'].reindex(df_rend.index).ffill()
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'yellow', 3: 'purple', 4: 'cyan',  5: 'magenta', 6: 'orange'}
        #
        figure = make_subplots(rows = 2, cols = 1, shared_xaxes = True, vertical_spacing = 0.05, row_heights = [0.67, 0.33])
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}}, width = 1000,
                                       xaxis2 = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis = {'title': {'text': 'Rendimento (%)', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis2 = {'title': {'text': 'DD portafoglio (%)', 'font': {'size': 20, 'color': 'white'}},
                                                 'tickfont': {'size': 16, 'color': 'white'}, 'dtick': 5, 'range': [dd.min()*100*1.05, 0], 'zeroline': False,
                                                 'tickvals': list(range(int(dd.min()*100)//5*5, 0, 5))}))
        for i, etf in enumerate(self.list_etf):
            figure.add_trace(go.Scatter(x = df_rend.index, y = self.nascondi_dopo_chiusura(df_rend['Rendimento', etf], quote_cum[etf]),
                                        name = f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})",
                                        line_color = dict_colori[i], opacity = 0.5), row = 1, col = 1)
        figure.add_trace(go.Scatter(x = df_rend.index, y = df_rend['Rendimento', 'Totale'], name = 'Totale', line_color = 'lime'), row = 1, col = 1)
        figure.add_trace(go.Scatter(x = dd.index, y = dd*100, line_color = 'lime', showlegend = False), row = 2, col = 1)
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        st.plotly_chart(figure)

    def grafico_controvalore(self) -> None:
        '''
        Funzione per fare il grafico dei controvalori.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_rend = self.df_rend.copy()
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        # capitale investito per ogni giorno
        capitale = self.df_vers_piv['Controvalore cumulato'].reindex(df_rend.index).ffill().fillna(0)
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'yellow', 3: 'purple', 4: 'cyan',  5: 'magenta', 6: 'orange'}
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}}, width = 1000,
                                       xaxis = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis = {'title': {'text': 'Controvalore portafoglio [€]', 'font': {'size': 20}}, 'tickfont': {'size': 16}}))
        for i, etf in enumerate(self.list_etf):
            figure.add_trace(go.Scatter(x = df_rend.index, y = self.nascondi_dopo_chiusura(df_rend['Valore', etf], df_rend['Quote cumulate', etf]),
                                        name = f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})", line_color = dict_colori[i]))
        figure.add_trace(go.Scatter(x = df_rend.index, y = df_rend['Valore'].sum(axis = 1), name = 'Totale', line_color = 'lime'))
        figure.add_trace(go.Scatter(x = df_rend.index, y = capitale.sum(axis = 1), name = 'Capitale investito', line = {'color': 'white', 'dash': 'dash'}))
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        st.plotly_chart(figure)

    def grafico_composizione_portf(self) -> None:
        '''
        Funzione per fare il grafico della composizione del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_vers_piv = self.df_vers_piv.copy()
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'yellow', 3: 'purple', 4: 'cyan',  5: 'magenta', 6: 'orange'}
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}}, width = 1000,
                                       xaxis = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis = {'title': {'text': 'Composizione portafoglio (%)', 'font': {'size': 20}}, 'tickfont': {'size': 16}}))
        for i, etf in enumerate(self.list_etf):
            figure.add_trace(go.Scatter(x = self.df_rend.index,
                                        y = self.nascondi_dopo_chiusura(100*self.df_rend['Valore', etf]/self.df_rend['Valore'].sum(axis = 1),
                                                                        self.df_rend['Quote cumulate', etf]),
                                        name = f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})", line_color = dict_colori[i]))
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        st.plotly_chart(figure)
    
    def main(self) -> None:
        '''
        Funzione per costruire la dashboard relativa al PAC.

        Args: None.

        Returns: None.
        '''
        placeholder = st.empty()
        with placeholder.container():
            #
            scelta_file = st.radio("Scegli un'opzione", options = ['File di default', 'Caricamento file'], index = None)
            # usa file di default
            if scelta_file == 'File di default':
                password = st.text_input(label = 'Immettere la password: ')
                if password == st.secrets['password']:
                    file_bytes = base64.b64decode(st.secrets['file_pac'])
                    file = io.BytesIO(file_bytes)
            # carica file
            if scelta_file == 'Caricamento file':
                st.markdown('''
                    Trascinare un foglio excel con le seguenti caratteristiche:
                    - Un foglio chiamato "Versamenti" con le seguenti colonne:
                        - **ETF**: contiene il codice ISIN dell'ETF;
                        - **Data**: contiene la data di acquisto;
                        - **Prezzo**: contiene il prezzo di acquisto;
                        - **Quote**: contiene il numero di quote acquistate.
                    - Un foglio chiamato "Legenda" con le seguenti colonne:
                        - **ISIN**: contiene il codice ISIN dell'ETF;
                        - **Ticker**: contiene il ticker dell'ETF, seguito da ".MI".
                    ''')
                file = st.file_uploader('Caricare file excel')
                button_run = st.button('Run', disabled = file is None)
        if (('button_run' in locals()) and (button_run == True)) or (('password' in locals()) and (password == st.secrets['password'])):
            placeholder.empty()
            #
            self.file = file
            # ottieni dati versametni
            self.leggi_dati_legenda()
            self.leggi_dati_versamenti()
            self.pivot_versamenti()
            # ottieni dati storici
            self.ottieni_dati_storici()
            self.calcola_rendimenti()
            # calcola DD del portafoglio
            self.calcola_dd_portafoglio()
            # ottieni tick per grafici
            self.tick_plot()
            st.header('Sintesi')
            self.tabella_sintesi()
            # produci grafici
            st.header('Rendimento del portafoglio')
            self.grafico_rendimenti()
            st.header('Controvalore del portafoglio')
            self.grafico_controvalore()
            st.header('Composizione del portafoglio')
            self.grafico_composizione_portf()

class DashboardLazy:
    def __init__(self) -> None:
        '''
        Classe per implementare la dashboard relativa ad un lazy portfolio.

        Args: None.

        Returns: None.
        '''
        pass

    def prezzo_medio_carico(self, df_quote: pd.DataFrame, df_prezzi: pd.DataFrame) -> pd.DataFrame:
        """
        Funzione per calcolare il prezzo medio di carico.

        Args:
            df_quote: Dataframe che contiene òe quote acquistate/vendute.
            df_prezzi: Dataframe che contiene i prezzi di acquisto/vendita.

        Returns:
            df_pmc: Dataframe con la colonna 'Prezzo medio di carico'.
        """
        # prezzo medio di carico (le vendite non influiscono)
        df_pmc = (df_quote.clip(0)*df_prezzi).fillna(0).cumsum()/df_quote.clip(0).cumsum()
        return df_pmc

    def leggi_dati_legenda(self) -> None:
        '''
        Funzione per leggere il dataframe che contiene la legenda degli ETF.

        Args: None.

        Returns: None.
        '''
        self.df_leg = pd.read_excel(self.file, sheet_name = 'Legenda')

    def leggi_dati_investimenti(self) -> None:
        '''
        Funzione per leggere il dataframe che contiene i dati degli investimenti (composizione in termini di quote e prezzi di acquisto/vendita).

        Args: None.

        Returns: None.
        '''
        df_comp = pd.read_excel(self.file, sheet_name = 'Composizione').set_index('Data')
        df_prezzi = pd.read_excel(self.file, sheet_name = 'Prezzi acquisto-vendita').set_index('Data')
        # quote acquistate/vendute
        df_quote = df_comp.copy()
        df_quote.iloc[1:] = df_quote.diff().iloc[1:]
        # prezzo medio di carico
        self.df_pmc = self.prezzo_medio_carico(df_quote = df_quote, df_prezzi = df_prezzi)
        #
        self.df_comp = df_comp
        self.df_prezzi = df_prezzi

    def ottieni_dati_storici(self) -> None:
        '''
        Funzione per ottenere i dati storici degli ETF.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        # dati storici
        df_hist = []
        for ticker in df_leg['Ticker']:
            tick = yq.Ticker(ticker)
            df_temp = tick.history(period = 'max').reset_index().rename(columns = {'date': 'Data'})
            df_temp['Data'] = pd.to_datetime(df_temp['Data'].astype(str).str.split(' ').str[0])
            df_temp = df_temp.set_index('Data')['adjclose'].loc[self.df_pmc.index.min():]
            df_temp = pd.DataFrame(df_temp).rename(columns = {'adjclose': df_leg.loc[df_leg['Ticker'] == ticker, 'ISIN'].values[0]})
            df_hist.append(df_temp)
        df_hist = pd.concat(df_hist, axis = 1).ffill(axis = 0)
        #
        self.df_hist = df_hist
        self.list_etf = df_hist.columns

    def calcola_composizione_pesi(self) -> None:
        '''
        Funzione per calolare la composizione ed i pesi del portafoglio nel corso del tempo.

        Args: None.

        Returns: None.
        '''
        df_comp = self.df_comp.copy()
        df_pmc = self.df_pmc.copy()
        df_hist = self.df_hist.copy()
        #
        df_comp_hist = pd.concat((pd.DataFrame(index = df_hist.index), df_comp), axis = 1).ffill().astype(int)
        df_pmc_hist = pd.concat((pd.DataFrame(index = df_hist.index), df_pmc), axis = 1).ffill()
        # controvalore storico per ogni strumento
        self.df_contr_hist = df_hist*df_comp_hist
        # peso storico di ogni strumento
        self.df_pesi_hist = (df_pmc_hist*df_comp_hist)/(df_pmc_hist*df_comp_hist).sum(axis = 1).values.reshape(-1, 1)
        # prezzo medio di carico storico di ogni strumento
        self.df_pmc_hist = df_pmc_hist
        # numero di quote nello storico di ogni strumento
        self.df_comp_hist = df_comp_hist

    def calcola_dd_portafoglio(self) -> None:
        '''
        Funzione per calolare il DD del portafoglio nel corso del tempo.

        Args: None.

        Returns: None.
        '''
        df_hist = self.df_hist
        df_comp_hist = self.df_comp_hist
        # rendimento rispetto al giorno precedente, con le quote del giorno precedente
        valore_attuale = (df_hist*df_comp_hist.shift(1)).sum(axis = 1)
        valore_prec = (df_hist.shift(1)*df_comp_hist.shift(1)).sum(axis = 1)
        # rendimento giornaliero
        rend = (valore_attuale - valore_prec)/valore_prec
        # rendimento cumulato
        rend = (1 + rend).cumprod()
        self.rend = rend
        # DD
        self.dd = ((rend - rend.cummax())/rend.cummax())

    def tick_plot(self) -> None:
        '''
        Funzione per fare ottenere i tick per i grafici.

        Args: None.

        Returns: None.
        '''
        df_hist = self.df_hist.copy()
        #
        dict_mesi = {1: 'Gen', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'Mag', 6: 'Giu', 7: 'Lug', 8: 'Ago', 9: 'Set', 10: 'Ott', 11: 'Nov', 12: 'Dic'}
        ticks = pd.date_range(df_hist.index.min(), df_hist.index.max(), freq = '3ME')
        ticktext = [f"{dict_mesi[d.month]} {d.year}" for d in ticks]
        #
        self.ticks = ticks
        self.ticktext = ticktext

    def calcola_tir(self, flussi: pd.Series) -> float:
        '''
        Funzione per calcolare il tasso interno di rendimento (TIR) annuo di una serie di flussi di cassa.

        Args:
            flussi: Serie dei flussi di cassa (negativi gli esborsi, positivi gli incassi), con le date come indice.

        Returns:
            tir: TIR annuo.
        '''
        anni = ((flussi.index - flussi.index[0]).days/365.25).to_numpy()
        van = lambda r: (flussi.to_numpy()/(1 + r)**anni).sum()
        # bisezione: il VAN decresce al crescere del tasso
        r_min, r_max = -0.99, 10
        for _ in range(200):
            tir = (r_min + r_max)/2
            if van(tir) > 0:
                r_min = tir
            else:
                r_max = tir
        return tir

    def tabella_sintesi(self) -> None:
        '''
        Funzione per mostrare la tabella di sintesi del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_comp = self.df_comp.copy()
        df_prezzi = self.df_prezzi.copy()
        df_contr_hist = self.df_contr_hist.copy()
        df_pmc_hist = self.df_pmc_hist.copy()
        df_comp_hist = self.df_comp_hist.copy()
        dd = self.dd.copy()
        rend = self.rend.copy()
        # valori all'ultima data
        controvalore = df_contr_hist.iloc[-1].sum()
        capitale = (df_pmc_hist*df_comp_hist).iloc[-1].sum()
        guadagno = controvalore - capitale
        guadagno_perc = guadagno/capitale*100
        # flussi di cassa: acquisti negativi, vendite positive, controvalore finale positivo
        quote = df_comp.diff().fillna(df_comp)
        flussi = -(quote*df_prezzi).fillna(0).sum(axis = 1)
        flussi = pd.concat((flussi[flussi != 0], pd.Series({df_contr_hist.index[-1]: controvalore}))).groupby(level = 0).sum()
        tir = self.calcola_tir(flussi)*100
        # volatilità annua
        volatilita = rend.pct_change().std()*np.sqrt(252)*100
        # tempo di recupero massimo
        t_rec_max = int(dd.index[np.where(dd >= 0)[0]].diff().days.max())
        t_ultimo_picco = int((dd.index[-1] - dd[dd >= 0].index[-1]).days)
        t_rec_max = max(t_rec_max, t_ultimo_picco)
        # tempo di recuper medio
        t_rec_med = dd.groupby((dd >= 0).cumsum()).idxmin() - dd.groupby((dd >= 0).cumsum()).idxmax()
        t_rec_med = t_rec_med[t_rec_med.dt.days > 0].dt.days.mean()
        # DD medio esclusi gli zeri
        dd_medio = dd[dd < 0].mean()
        #
        df_sintesi = pd.DataFrame({'': ['Controvalore', 'Capitale investito', 'Guadagno', 'Guadagno (%)', 'TIR', 'Volatilità annua', 'DD attuale',
                                                  'DD medio', 'DD massimo', 'Tempo di recupero massimo', 'Tempo di recupero medio', 'Anni trascorsi'],
                                   'Valore': [f'{controvalore:,.2f} €'.replace(',', ' '), f'{capitale:,.2f} €'.replace(',', ' '), f'{guadagno:,.2f} €'.replace(',', ' '),
                                              f'{guadagno_perc:.1f}%', f'{tir:.1f}%', f'{volatilita:.1f}%', f'{dd.iloc[-1]*100:.1f}% ({t_ultimo_picco} giorni)',
                                              f'{dd_medio*100:.1f}%', f'{dd.min()*100:.1f}% ({dd.idxmin().strftime("%Y-%m-%d")})',
                                              f'{t_rec_max} giorni', f'{t_rec_med:.0f} giorni', f'{df_contr_hist.index[[0, -1]].diff().dropna().days[0]/365.25:.1f}']})
        # st.table(df_sintesi.set_index(''))
        col, _ = st.columns([1, 2])
        with col:
            st.table(df_sintesi.set_index('Indicatore').rename_axis(None))

    def grafico_rendimento(self) -> None:
        '''
        Funzione per fare il grafico del rendimento del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_pesi_hist = self.df_pesi_hist.copy()
        df_pmc_hist = self.df_pmc_hist.copy()
        df_hist = self.df_hist.copy()
        df_contr_hist = self.df_contr_hist.copy()
        dd = self.dd
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        #
        figure = make_subplots(rows = 2, cols = 1, shared_xaxes = True, vertical_spacing = 0, row_heights = [0.67, 0.33], specs = [[{'secondary_y': True}], [{}]])
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, width = 1000, template = 'plotly_dark', showlegend = False,
                                       xaxis2 = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis1 = {'title': {'text': 'Rendimento portafoglio (%)', 'font': {'size': 20, 'color': 'lime'}},
                                               'tickfont': {'size': 16, 'color': 'lime'}},
                                       yaxis2 = {'title': {'text': 'Controvalore portafoglio [€]', 'font': {'size': 20, 'color': 'rgba(255, 0, 0, 0.5)'}},
                                               'tickfont': {'size': 16, 'color': 'rgba(255, 0, 0, 0.5)'}, 'overlaying': 'y', 'side': 'right', 'showgrid': False},
                                       yaxis3 = {'title': {'text': 'DD portafoglio (%)', 'font': {'size': 20, 'color': 'lime'}},
                                                 'tickfont': {'size': 16, 'color': 'lime'}, 'range': [dd.min()*100*1.05, 0], 'zeroline': False,
                                                 'tickvals': list(range(int(dd.min()*100)//2*2, 0, 2))}))
        figure.add_trace(go.Scatter(x = df_contr_hist.index, y = ((df_hist - df_pmc_hist)/df_pmc_hist*df_pesi_hist*100).sum(axis = 1), line_color = 'lime'),
                         row = 1, col = 1)
        figure.add_trace(go.Scatter(x = df_contr_hist.index, y = df_contr_hist.sum(axis = 1), line_color = 'red', yaxis = 'y2', opacity = 0.5, showlegend = False),
                         row = 1, col = 1, secondary_y = True)
        figure.add_trace(go.Scatter(x = df_contr_hist.index, y = dd*100, line_color = 'lime', showlegend = False), row = 2, col = 1)
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        #
        st.plotly_chart(figure)

    def grafico_rendimento_etf(self) -> None:
        '''
        Funzione per fare il grafico del rendimento di ogni strumento del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_pmc_hist = self.df_pmc_hist.copy()
        df_hist = self.df_hist.copy()
        df_contr_hist = self.df_contr_hist.copy()
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'lime', 3: 'magenta', 4: 'cyan',  5: 'purple', 6: 'orange'}
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}}, width = 1000,
                                       xaxis = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis = {'title': {'text': 'Rendimento (%)', 'font': {'size': 20}}, 'tickfont': {'size': 16}}))
        for i, etf in enumerate(self.list_etf):
            figure.add_trace(go.Scatter(x = df_contr_hist.index, y = ((df_hist - df_pmc_hist)/df_pmc_hist*100)[etf],
                                        name = f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})", line_color = dict_colori[i]))
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        st.plotly_chart(figure)

    def grafico_guadagno_etf(self) -> None:
        '''
        Funzione per fare il grafico della guadagno in € di ogni strumento del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_hist = self.df_hist.copy()
        df_pmc_hist = self.df_pmc_hist.copy()
        df_comp_hist = self.df_comp_hist.copy()
        # guadagno latente all'ultima data
        plusv = ((df_hist - df_pmc_hist)*df_comp_hist).iloc[-1]
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'lime', 3: 'magenta', 4: 'cyan',  5: 'purple', 6: 'orange'}
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', showlegend = False, width = 1000, separators = ',.',
                                       xaxis = {'tickfont': {'size': 16}},
                                       yaxis = {'title': {'text': 'Guadagno [€]', 'font': {'size': 20}}, 'tickfont': {'size': 16}}))
        figure.add_trace(go.Bar(x = [f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})" for etf in self.list_etf],
                                y = plusv[self.list_etf], marker_color = [dict_colori[i] for i in range(len(self.list_etf))],
                                texttemplate = '%{y:,.0f} €', textposition = 'outside', textfont = {'size': 16}))
        st.plotly_chart(figure)

    def grafico_allocazione(self) -> None:
        '''
        Funzione per fare il grafico dell'allocazione del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_pesi_hist = self.df_pesi_hist.copy()
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'lime', 3: 'magenta', 4: 'cyan',  5: 'purple', 6: 'orange'}
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}, 'traceorder': 'normal'},
                                       xaxis = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis1 = {'title': {'text': 'Allocazione per strumento (%)', 'font': {'size': 20}}, 'tickfont': {'size': 16}}))
        for i, etf in enumerate(self.list_etf):
            figure.add_trace(go.Scatter(x = df_pesi_hist.index, y = df_pesi_hist[etf]*100, stackgroup = 'one',
                                        name = f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})",
                                        line_color = get_rgba(colore = dict_colori[i], trasparenza = 0.5),
                                        fillcolor = get_rgba(colore = dict_colori[i], trasparenza = 0.7)))
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        st.plotly_chart(figure)

    def grafico_controvalore(self) -> None:
        '''
        Funzione per fare il grafico del controvalore degli strumenti del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_pesi_hist = self.df_pesi_hist.copy()
        df_contr_hist = self.df_contr_hist.copy()
        ticks = self.ticks.copy()
        ticktext = self.ticktext.copy()
        #
        dict_colori = {0: 'red', 1: 'blue', 2: 'lime', 3: 'magenta', 4: 'cyan',  5: 'purple', 6: 'orange'}
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}, 'traceorder': 'normal'},
                                       width = 1000, xaxis = {'title': {'text': 'Data', 'font': {'size': 20}}, 'tickfont': {'size': 16}},
                                       yaxis1 = {'title': {'text': 'Controvalore per strumento (%)', 'font': {'size': 20}}, 'tickfont': {'size': 16}}))
        for i, etf in enumerate(self.list_etf):
            figure.add_trace(go.Scatter(x = df_pesi_hist.index, y = df_contr_hist[etf]/df_contr_hist.sum(axis = 1).values*100, stackgroup = 'one',
                                        name = f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})",
                                        line_color = get_rgba(colore = dict_colori[i], trasparenza = 0.5),
                                        fillcolor = get_rgba(colore = dict_colori[i], trasparenza = 0.7)))
        figure.update_xaxes(tickvals = ticks, ticktext = ticktext, showgrid = True)
        st.plotly_chart(figure)

    def grafico_correlazione(self) -> None:
        '''
        Funzione per fare la heatmap della correlazione fra gli strumenti del portafoglio.

        Args: None.

        Returns: None.
        '''
        df_leg = self.df_leg.copy()
        df_hist = self.df_hist.copy()
        # solo triangolo inferiore, senza diagonale (prima riga e ultima colonna restano vuote e si tolgono)
        corr = df_hist.pct_change().corr()
        corr = corr.where(np.tril(np.ones(corr.shape, dtype = bool), k = -1)).iloc[1:, :-1]
        #
        figure = go.Figure()
        figure.update_layout(go.Layout(margin = {'l': 20, 't': 20, 'r': 20, 'b': 20}, template = 'plotly_dark', legend = {'font': {'size': 14}}, height = 700,
                                       xaxis = {'tickfont': {'size': 16}, 'tickangle': -90, 'showgrid': False},
                                       yaxis1 = {'tickfont': {'size': 16}, 'autorange': 'reversed', 'showgrid': False}))
        figure.add_trace(go.Heatmap(x = [f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})" for etf in corr.columns],
                                    y = [f"{etf} ({df_leg.loc[df_leg['ISIN'] == etf, 'Ticker'].values[0]})" for etf in corr.index], z = corr,
                                    text = corr.map(lambda v: f'{v:.3f}' if pd.notna(v) else ''), texttemplate = '%{text}', textfont = {'size': 15, 'color': 'black'},
                                    colorscale = 'Spectral_r', zmin = -1, zmax = 1,
                                    colorbar = {'title': {'text': 'Correlazione', 'font': {'size': 16}}, 'tickfont': {'size': 14}}, xgap = 1, ygap = 1))
        st.plotly_chart(figure)
    
    def main(self) -> None:
        '''
        Funzione per costruire la dashboard relativa al lazy portfolio.

        Args: None.

        Returns: None.
        '''
        placeholder = st.empty()
        with placeholder.container():
            #
            scelta_file = st.radio("Scegli un'opzione", options = ['File di default', 'Caricamento file'], index = None)
            # usa file di default
            if scelta_file == 'File di default':
                password = st.text_input(label = 'Immettere la password: ')
                if password == st.secrets['password']:
                    file_bytes = base64.b64decode(st.secrets['file_lazy'])
                    file = io.BytesIO(file_bytes)
            # carica file
            if scelta_file == 'Caricamento file':
                st.markdown('''
                    Trascinare un foglio excel con le seguenti caratteristiche:
                    - Un foglio chiamato "Composizione" con le seguenti colonne:
                        - **Data**: contiene la data di acquisto;
                        - Una colonna per ogni ETF (con il nome dato dall'ETF stesso) che indica il numero di quote
                          possedute nel tempo.
                    - Un foglio chiamato "Prezzi acquisto-vendita" con le seguenti colonne:
                        - **Data**: contiene la data di acquisto;
                        - Una colonna per ogni ETF (con il nome dato dall'ETF stesso) che indica i prezzi medi di
                          acquisto/vendita nel corso del tempo.
                    - Un foglio chiamato "Legenda" con le seguenti colonne:
                        - **ISIN**: contiene il codice ISIN dell'ETF;
                        - **Ticker**: contiene il ticker dell'ETF, seguito da ".MI".
                    ''')
                file = st.file_uploader('Caricare file excel')
                button_run = st.button('Run', disabled = file is None)
        if (('button_run' in locals()) and (button_run == True)) or (('password' in locals()) and (password == st.secrets['password'])):
            placeholder.empty()
            #
            self.file = file
            # ottieni dati versametni
            self.leggi_dati_legenda()
            self.leggi_dati_investimenti()
            # ottieni dati storici
            self.ottieni_dati_storici()
            # calcola composizione del portafoglio e pesi
            self.calcola_composizione_pesi()
            # calcola DD del portafoglio
            self.calcola_dd_portafoglio()
            # ottieni tick per grafici
            self.tick_plot()
            st.header('Sintesi')
            self.tabella_sintesi()
            # produci grafici
            st.header('Rendimento del portafoglio')
            self.grafico_rendimento()
            st.header('Rendimento per strumento')
            self.grafico_rendimento_etf()
            st.header('Guadagno per strumento')
            self.grafico_guadagno_etf()
            st.header('Allocazione percentuale per strumento')
            self.grafico_allocazione()
            st.header('Controvalore per strumento')
            self.grafico_controvalore()
            st.header('Correlazione fra gli strumenti')
            self.grafico_correlazione()

if __name__ == '__main__':
    st.set_page_config(layout = 'wide')
    #
    analisi = st.radio(label = 'Tipo di analisi', options = ['PAC', 'Lazy portfolio'], index = None)
    #
    if analisi == 'PAC':
        DashboardPAC().main()
    elif analisi == 'Lazy portfolio':
        DashboardLazy().main()